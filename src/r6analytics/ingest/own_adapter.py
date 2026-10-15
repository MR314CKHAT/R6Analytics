"""Production ingest adapter built entirely on our own decoders (stage S5).

`OwnDecoderAdapter` turns a `.rec` file into a `RawRound` with
``parser.kind == "own"``. It needs nothing but the standard library: container
(S1), kill feed (S2), roster/swaps/scoreboard/site (S3) and defuser (S4).

The payload deliberately uses the same schema as the dev-time oracle, so every
layer above the ingest boundary works unchanged. Where our decoders know MORE or
BETTER than the oracle, the payload says so explicitly instead of silently
diverging (docs/REPLAY_FORMAT.md section 12):

* ``players[].id`` is the real numeric player id (oracle: a constant garbage
  value for 84/270 players) and ``players[].operator`` has swaps applied with
  correct attribution (oracle: 12/270 wrong).
* ``teams[].won`` / ``winCondition`` come from this round's header score delta
  and sit on the actual winner (oracle: both teams "won" in 4/27 rounds).
* defuser events carry the real planter/disabler (oracle: always players[0]),
  and plant/disable *start* events are emitted.
* ``stats[].score`` / ``assists`` come from the in-game scoreboard as per-round
  deltas (oracle: 0 for all 270 entries); cumulative values sit under
  ``stats[].scoreboard``.
* ``healthEvents`` (not in the oracle schema): every hit taken, heal, revive,
  down and death from the players' health components, with hp before/after;
  ``Downed`` / ``Revived`` / ``Death`` (death without a killer) join the match
  feedback.
* ``reinforcements`` (team level: remaining pool over time) and ``gadgetEvents``
  (per player: operator gadget / secondary gadget / drone count decreases) - the
  latter is capability ``gadget_usage`` = partial (type not decoded).
* ``shotEvents`` (every magazine decrease of a player's weapon) and, on
  ``healthEvents`` of kind ``damage``, ``attacker`` + ``attribution``
  (``probable`` / ``ambiguous``): the enemy whose shot is nearest before the
  hit - capability ``damage_attribution`` = partial (docs 11.13).
* ``deployableEvents``: gadgets and drones placed (``deployed``) or gone
  (``removed`` = destroyed or picked up) per player, from the deployable
  arrays of class 2165E792 (docs 11.14).
* ``playerPositions`` (docs 14): every player's world x/y/z track from the
  movement section, bound to the player through the pawn spawn record
  (operator id), down-sampled to about one sample per second on an
  ESTIMATED clock (``movementClock``); ``players[].loadout`` names the
  weapons and gadgets from the same record, ``players[].spawnPosition`` is
  where the pawn spawned; ``destructionEvents`` are wall hits with the
  player who made them and the panel position (capability
  ``wall_destruction`` = partial: no hole size or kind, time estimated).
* ``playerRooms`` (not in the oracle schema) is every player's room-by-room path
  with clock and phase, cut at the player's death; kill and defuser entries carry
  the rooms of the players involved (``killerRoom`` / ``targetRoom`` / ``room``).

Anything that cannot be decoded is ``None``/absent plus a note in
`RawRound.quality` - never a placeholder value.
"""

from __future__ import annotations

import bisect

from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from pathlib import Path
from typing import Callable, Any

from .. import __version__
from ..config.models import Config
from ..decoder.container import RecContainer, available_backend, load
from ..decoder.defuser import DefuserAction, decode_defuser_actions
from ..decoder.header import HeaderPlayer, decode_header
from ..decoder.health import (
    STATE_DEAD,
    STATE_DOWN,
    STATE_NAMES,
    HealthSnapshot,
    decode_health,
)
from ..decoder.match_feedback import TimeRecord, decode_kill_records, decode_time_records
from ..decoder.players import PlayerRecord, decode_operator_swaps, decode_player_records
from ..decoder.rooms import RoomSample, decode_room_samples
from ..decoder.scanner import PatternSet, load_patterns
from ..decoder.scoreboard import ScoreboardRow, decode_scoreboard
from ..decoder.site import decode_site_records, site_for_defending_team
from ..decoder.utility import decode_gadget_counts, decode_reinforcement_pool
from ..decoder.deployables import PLAYER_KINDS, STATE_DEPLOYED, STATE_REMOVED, decode_deployables
from ..decoder.ownership import build_ownership
from ..decoder.interactions import attribute_reinforcements, decode_interaction_ends
from ..decoder.pawns import PawnSpawn, decode_pawn_spawns, decode_positions, map_pawns_to_players
from ..decoder.movement_clock import Anchor, MovementClock
from ..decoder.destruction import decode_destruction, decode_world_objects
from ..decoder.weapons import HitAttribution, Shot, attribute_hits, decode_magazines, decode_shots
from .base import ParserIdentity, RawRound
from .game_ids import GameIds, load_game_ids

# Match-feedback type ids, identical to the oracle's vocabulary (None = own-only).
_FEEDBACK_IDS = {
    "Kill": 0,
    "Death": 1,
    "Downed": None,
    "Revived": None,
    "DefuserPlantStart": 2,
    "DefuserPlantComplete": 3,
    "DefuserDisableStart": 4,
    "DefuserDisableComplete": 5,
    "OperatorSwap": 7,
}


def _clock(seconds: int) -> str:
    return f"{seconds // 60}:{seconds % 60:02d}"


#: Measured preparation countdown (config `clock.prep_clock_seconds`): ticks above
#: it can only belong to the action clock.
_PREP_CLOCK_SECONDS = 45
#: Measured action countdown (config `clock.action_clock_seconds`).
_ACTION_CLOCK_SECONDS = 180


class _Clock:
    """Latest validated tick at or before a payload offset, plus its phase.

    The tick stream itself shows the phases (docs/REPLAY_FORMAT.md 11.6): the first
    tick above the preparation clock starts the action phase, and everything after
    a completed plant runs on the defuser countdown.
    """

    def __init__(self, ticks: tuple[TimeRecord, ...], plant_offset: int | None = None) -> None:
        self._ticks = ticks
        self._offsets = [t.offset for t in ticks]
        self._action_start = next(
            (t.offset for t in ticks if t.seconds > _PREP_CLOCK_SECONDS), None
        )
        self._plant_offset = plant_offset

    def at(self, offset: int) -> int | None:
        index = bisect_right(self._offsets, offset) - 1
        if index < 0:
            return None
        if index == 0 and self._opens_with_zero():
            # The stream opens with a 0 tick before the 44..0 preparation countdown;
            # what is written there is the round-start state (full prep clock).
            return _PREP_CLOCK_SECONDS
        return self._ticks[index].seconds

    def _opens_with_zero(self) -> bool:
        return (
            len(self._ticks) > 1
            and self._ticks[0].seconds == 0
            and 0 < self._ticks[1].seconds <= _PREP_CLOCK_SECONDS
        )

    def phase(self, offset: int) -> str:
        if self._plant_offset is not None and offset > self._plant_offset:
            return "post_plant"
        if self._action_start is not None and offset >= self._action_start:
            return "action"
        return "preparation"

    def after_end(self, offset: int) -> bool:
        """Past the trailing ``0`` end marker (round-end state writes, not play)."""
        if len(self._ticks) > 1 and self._ticks[-1].seconds == 0 and self._ticks[-2].seconds > 1:
            return offset >= self._ticks[-1].offset
        return False

    def movement_end(self, payload_size: int) -> int:
        """Where the movement section ends: the first real tick (docs 11.11)."""
        if len(self._ticks) > 1:
            return self._ticks[1].offset
        return self._ticks[0].offset if self._ticks else payload_size

    def elapsed_action(self, offset: int) -> float | None:
        """Seconds since the action phase started (negative during preparation).

        ``None`` after a completed plant (the defuser countdown is not on this axis).
        """
        seconds = self.at(offset)
        if seconds is None:
            return None
        phase = self.phase(offset)
        if phase == "action":
            return float(_ACTION_CLOCK_SECONDS - seconds)
        if phase == "preparation":
            return float(-seconds)
        return None

    def round_end(self) -> dict[str, Any] | None:
        """Clock at round end: the tick before the trailing ``0`` end marker.

        Measured: every round's tick stream ends with ``0`` after the last real
        value (e.g. ``... 19 18 0`` - the round ended at 18).
        """
        if not self._ticks:
            return None
        last = self._ticks[-1]
        if last.seconds == 0 and len(self._ticks) > 1 and self._ticks[-2].seconds > 1:
            last = self._ticks[-2]
        return {
            "time": _clock(last.seconds),
            "timeInSeconds": last.seconds,
            "phase": self.phase(last.offset),
        }


class _Rooms:
    """Room samples per player entity, cut at the player's death.

    Measured: in 14/199 deaths the dead body still crosses a room boundary 1-3 s
    later; those samples are not the player's position and are dropped.
    """

    def __init__(self, samples: tuple[RoomSample, ...], deaths: dict[int, int]) -> None:
        self._by_player: dict[int, list[RoomSample]] = defaultdict(list)
        for sample in samples:
            death = deaths.get(sample.player_entity_id)
            if death is not None and sample.offset > death:
                continue
            self._by_player[sample.player_entity_id].append(sample)
        self._offsets = {p: [s.offset for s in ss] for p, ss in self._by_player.items()}

    def at(self, player: int | None, offset: int) -> str | None:
        """Last room the player was in before *offset*."""
        if player is None:
            return None
        samples = self._by_player.get(player, [])
        index = bisect_left(self._offsets.get(player, []), offset) - 1
        while index >= 0 and samples[index].room is None:
            index -= 1
        return samples[index].room if index >= 0 else None

    def path(self, player: int | None, clock: _Clock) -> list[dict[str, Any]]:
        """Room changes in time order (consecutive duplicates and "nowhere" removed)."""
        out: list[dict[str, Any]] = []
        for sample in self._by_player.get(player, []) if player is not None else []:
            seconds = clock.at(sample.offset)
            if sample.room is None or seconds is None:
                continue
            if out and out[-1]["room"] == sample.room:
                continue
            out.append(
                {
                    "time": _clock(seconds),
                    "timeInSeconds": seconds,
                    "phase": clock.phase(sample.offset),
                    "room": sample.room,
                }
            )
        return out


def _feedback(name: str, username: str | None, seconds: int | None, **extra: Any) -> dict[str, Any] | None:
    if seconds is None:
        return None  # an event without a clock is not emitted (no fabricated time)
    entry: dict[str, Any] = {"type": {"name": name, "id": _FEEDBACK_IDS[name]}}
    if username is not None:
        entry["username"] = username
    entry.update(extra)
    entry["time"] = _clock(seconds)
    entry["timeInSeconds"] = seconds
    return entry


def _percentage(part: int, whole: int) -> float | int:
    if not whole:
        return 0
    value = part / whole * 100
    return int(value) if value == int(value) else value


def _one_vs_x(
    kills: list[tuple[str, str]], team_of: dict[str, int | None], winner: int | None
) -> dict[str, int]:
    """1vX: a winning-team player who became their team's last survivor.

    X = opponents alive at that moment. Reproduces the oracle's 7/7 entries on the
    corpus with no extra ones (docs/REPLAY_FORMAT.md section 12).
    """
    if winner is None:
        return {}
    alive: dict[int, set[str]] = {0: set(), 1: set()}
    for name, team in team_of.items():
        if team in alive:
            alive[team].add(name)
    out: dict[str, int] = {}
    for _killer, victim in kills:
        team = team_of.get(victim)
        if team in alive:
            alive[team].discard(victim)
        if len(alive[winner]) == 1:
            survivor = next(iter(alive[winner]))
            out.setdefault(survivor, len(alive[1 - winner]))
    return out


class OwnDecoderAdapter:
    """`ReplayParser` implementation on top of `r6analytics.decoder`."""

    def __init__(
        self,
        config: Config | None = None,
        *,
        game_ids: GameIds | None = None,
        pattern_set: PatternSet | None = None,
    ) -> None:
        self._config = config
        self._ids = game_ids or load_game_ids()
        self._patterns = pattern_set or load_patterns()

    @property
    def identity(self) -> ParserIdentity:
        return ParserIdentity(
            name="r6analytics-decoder",
            version=__version__,
            kind="own",
            note="own stdlib decoder (container, kill feed, roster, swaps, scoreboard, site, defuser)",
        )

    def available(self) -> bool:
        return available_backend()

    def parse_round(self, path: Path) -> RawRound:
        container = load(path)
        payload, notes = build_round_payload(container, self._ids, self._patterns)
        return RawRound(source_path=path, payload=payload, parser=self.identity, quality=tuple(notes))

    def parse_match(self, root: Path) -> list[RawRound]:
        files = sorted(root.rglob("*.rec")) if root.is_dir() else [root]
        if not files:
            raise FileNotFoundError(f"no .rec files under {root}")
        rounds = [self.parse_round(path) for path in files]
        rounds.sort(
            key=lambda r: (
                int(r.payload.get("roundNumber") or 0),
                int(r.payload.get("overtimeRoundNumber") or 0),
                r.filename,
            )
        )
        return rounds


def build_round_payload(
    container: RecContainer, ids: GameIds, patterns: PatternSet
) -> tuple[dict[str, Any], list[str]]:
    """Decode one container into the oracle-compatible payload (+ quality notes)."""
    header = decode_header(container)
    data = container.payload
    notes: list[str] = []

    records = merge_player_records(decode_player_records(data, patterns))
    by_entity = {r.entity_id: r for r in records if r.entity_id is not None}
    by_player_id = {r.player_id: r for r in records if r.player_id is not None}
    swaps = decode_operator_swaps(data, frozenset(by_entity), patterns)
    kills = decode_kill_records(data, patterns)
    actions = decode_defuser_actions(data, patterns)
    plant_offset = next(
        (a.completion_offset for a in actions if a.kind == "plant" and a.completed), None
    )
    clock = _Clock(decode_time_records(data, patterns), plant_offset)
    rows = {row.owner_entity_id: row for row in decode_scoreboard(data)}
    sites = decode_site_records(data)

    sides = {team: header.team_side(team) for team in (0, 1)}
    defending = next((team for team, side in sides.items() if side == "Defense"), None)
    site_record = site_for_defending_team(sites, defending)
    site = site_record.label if site_record else None
    if site is None:
        notes.append(f"site not decoded ({len(sites)} site records, defending team {defending})")

    last_swap: dict[int, int] = {}
    for swap in swaps:
        last_swap[swap.entity_id] = swap.operator_id

    def username_of(entity: int | None) -> str | None:
        record = by_entity.get(entity) if entity is not None else None
        return record.username if record else None

    entity_of = {r.username: r.entity_id for r in records if r.entity_id is not None}
    deaths: dict[int, int] = {}
    for kill in kills:
        victim = entity_of.get(kill.target_username)
        if victim is not None:
            deaths.setdefault(victim, kill.offset)
    rooms = _Rooms(decode_room_samples(data, frozenset(by_entity)), deaths)
    ownership = build_ownership(data)
    side_of_entity: dict[int, str | None] = {}
    for record in records:
        if record.entity_id is None:
            continue
        hp = header.player_by_id(record.player_id) if record.player_id is not None else None
        side_of_entity[record.entity_id] = hp.side if hp else None
    shots = tuple(
        shot
        for shot in decode_shots(data, frozenset(by_entity), ownership)
        if clock.at(shot.offset) is not None and not clock.after_end(shot.offset)
    )
    snapshots = decode_health(data, frozenset(by_entity))
    magazines = tuple(
        m for m in decode_magazines(data, frozenset(by_entity), ownership)
        if clock.at(m.offset) is not None and not clock.after_end(m.offset)
    )
    movement = _movement(data, clock, records, swaps, ids, side_of_entity, snapshots, username_of, notes, ownership)

    # --- players (header order, joined on the numeric player id) -------------
    # Notes never carry usernames or player ids: publishable output pseudonymizes
    # by exact value, so an identifier inside prose would survive redaction.
    players: list[dict[str, Any]] = []
    joined: set[int] = set()
    for hp in header.players:
        record = by_player_id.get(hp.player_id)
        if record is None:
            notes.append(f"header player #{hp.index} has no payload record")
        else:
            joined.add(id(record))
        players.append(_player_entry(hp.player_id, record, hp, last_swap, ids, site, notes))
    for index, record in enumerate(records):
        if id(record) not in joined:
            notes.append(f"payload player record #{index} has no header row; team unknown")
            players.append(_player_entry(record.player_id, record, None, last_swap, ids, site, notes))

    for entry in players:
        entity = entity_of.get(entry.get("username"))
        spawn = movement["spawn_of_player"].get(entity)
        if spawn is not None:
            entry["loadout"] = {
                slot: {"name": ids.item_name(game_id), "id": game_id}
                for slot, game_id in spawn.loadout.items()
                if game_id
            }
            # Measured: on Y10S1 the record's position is the spawn; on Y11S3 it is
            # a placeholder near the origin. The first position packet is the spawn
            # on both builds, so it wins when present.
            first = movement["first_position"].get(entity)
            entry["spawnPosition"] = _xyz(first) if first is not None else _xyz(spawn.position)

    # --- teams + outcome -------------------------------------------------------
    winner = header.round_winner()
    if winner is None:
        notes.append(
            f"round winner not derivable from header scores "
            f"{header.starting_scores} -> {header.scores}"
        )
    plant_done = any(a.kind == "plant" and a.completed for a in actions)
    disable_done = any(a.kind == "disable" and a.completed for a in actions)
    dead = {kill.target_username for kill in kills if kill.target_username}
    members: dict[int, set[str]] = {0: set(), 1: set()}
    for entry in players:
        if entry.get("teamIndex") in (0, 1) and entry.get("username"):
            members[entry["teamIndex"]].add(entry["username"])
    round_end = clock.round_end()
    teams: list[dict[str, Any]] = []
    for index in (0, 1):
        start, end = header.starting_scores[index], header.scores[index]
        team: dict[str, Any] = {
            "name": header.team_names[index],
            "startingScore": start,
            "score": end,
            "won": winner == index,
            "role": sides[index],
        }
        if winner == index:
            opponents = members[1 - index]
            condition = derive_win_condition(
                sides[index], plant_done, disable_done,
                bool(opponents) and opponents <= dead, round_end,
            )
            if condition:
                team["winCondition"] = condition
        teams.append(team)

    # --- match feedback (payload order) ----------------------------------------
    feedback: list[tuple[int, dict[str, Any]]] = []
    for kill in kills:
        if not kill.has_killer:  # death without a killer (suicide, fall, own gadget)
            entry = _feedback(
                "Death", kill.target_username, kill.time_seconds,
                room=rooms.at(entity_of.get(kill.target_username), kill.offset),
            )
            if entry:
                feedback.append((kill.offset, entry))
            continue
        feedback.append(
            (
                kill.offset,
                {
                    "type": {"name": "Kill", "id": 0},
                    "username": kill.killer_username,
                    "target": kill.target_username,
                    "headshot": kill.headshot,
                    "time": kill.clock,
                    "timeInSeconds": kill.time_seconds,
                    "killerRoom": rooms.at(entity_of.get(kill.killer_username), kill.offset),
                    "targetRoom": rooms.at(entity_of.get(kill.target_username), kill.offset),
                },
            )
        )
    for swap in swaps:
        entry = _feedback(
            "OperatorSwap",
            username_of(swap.entity_id),
            clock.at(swap.offset),
            operator={"name": ids.operator_name(swap.operator_id), "id": swap.operator_id},
        )
        if entry:
            feedback.append((swap.offset, entry))
    for action in actions:
        feedback.extend(
            _defuser_feedback(action, username_of(action.owner_entity_id), clock, rooms)
        )
    health_events, dbno = _health_events(
        snapshots, clock, rooms, username_of,
        shots=shots, side_of=side_of_entity.get,
    )
    feedback.extend(dbno)
    feedback.sort(key=lambda item: item[0])
    for offset, entry in feedback:
        entry.setdefault("phase", clock.phase(offset))

    # --- stats -----------------------------------------------------------------
    stats = _stats(players, kills, rows, by_player_id, winner)

    payload: dict[str, Any] = {
        "gameVersion": header.game_version,
        "codeVersion": header.code_version,
        "timestamp": header.timestamp,
        "matchType": {"name": ids.match_type(header.match_type_id), "id": header.match_type_id},
        "map": {"name": ids.map_name(header.world_id), "id": header.world_id},
        "site": site,
        "recordingPlayerID": header.recording_player_id,
        "recordingProfileID": header.recording_profile_id,
        "additionalTags": header.additional_tags,
        "gamemode": {"name": ids.game_mode(header.gamemode_id), "id": header.gamemode_id},
        "roundsPerMatch": header.rounds_per_match,
        "roundsPerMatchOvertime": header.rounds_per_match_overtime,
        "roundNumber": header.round_number,
        "overtimeRoundNumber": header.overtime_round_number,
        "teams": teams,
        "players": players,
        "gmSettings": list(header.gm_settings),
        "playlistCategory": header.playlist_category,
        "matchID": header.match_id,
        "matchFeedback": [entry for _, entry in feedback],
        "stats": stats,
        "roundEnd": clock.round_end(),
        "healthEvents": health_events,
        "reinforcements": _reinforcements(decode_reinforcement_pool(data), clock),
        "gadgetEvents": _gadget_events(
            decode_gadget_counts(data, frozenset(by_entity)), clock, rooms, username_of
        ),
        "shotEvents": _shot_events(shots, clock, rooms, username_of),
        "deployableEvents": _deployable_events(
            decode_deployables(data, frozenset(by_entity), ownership), clock, rooms, username_of
        ),
        "playerPositions": movement["tracks"],
        "destructionEvents": movement["destruction"],
        "movementClock": movement["clock"],
        "reinforcementEvents": movement["reinforcement_events"],
        "magazineEvents": _magazine_events(magazines, clock, username_of),
        "playerRooms": [
            {
                "username": player.get("username"),
                "rooms": rooms.path(entity_of.get(player.get("username")), clock),
            }
            for player in players
        ],
    }
    for label, value in (
        ("map", payload["map"]["name"]),
        ("match type", payload["matchType"]["name"]),
        ("game mode", payload["gamemode"]["name"]),
    ):
        if value is None:
            notes.append(f"{label} id not in the measured name tables (config/)")
    return payload, notes


def merge_player_records(records: tuple[PlayerRecord, ...]) -> list[PlayerRecord]:
    """Fold repeated declarations of the same player into one record.

    Measured on Y11S3: a player can be declared again mid-round (reconnect) with an
    empty operator (0) and sometimes no entity. The first declaration wins; its
    missing fields are filled from later ones. Y10S1 never repeats a player.
    """
    merged: dict[object, PlayerRecord] = {}
    order: list[object] = []
    for record in records:
        key = record.player_id if record.player_id is not None else ("name", record.username)
        first = merged.get(key)
        if first is None:
            merged[key] = record
            order.append(key)
            continue
        merged[key] = PlayerRecord(
            offset=first.offset,
            username=first.username,
            initial_operator_id=first.initial_operator_id or record.initial_operator_id or None,
            entity_id=first.entity_id or record.entity_id,
            profile_id=first.profile_id or record.profile_id,
            player_id=first.player_id,
            spawn=first.spawn or record.spawn,
        )
    return [merged[key] for key in order]


def _player_entry(
    player_id: int | None,
    record: PlayerRecord | None,
    hp: HeaderPlayer | None,
    last_swap: dict[int, int],
    ids: GameIds,
    site: str | None,
    notes: list[str],
) -> dict[str, Any]:
    operator_id: int | None = None
    if record is not None:
        operator_id = last_swap.get(record.entity_id, record.initial_operator_id)
    if operator_id == 0:
        operator_id = None  # measured on the current build: a reconnect record carries operator 0 = none
    operator_name = ids.operator_name(operator_id)
    role_name = hp.role_name if hp is not None else None
    if operator_id is None and role_name:
        # the header is the referee for operators: a reconnect record without an
        # operator write still has its rolename in the header
        resolved = ids.operator_by_role_name(role_name)
        if resolved is not None:
            operator_id, operator_name = resolved
            notes.append("operator of a reconnected player taken from the header rolename")
    if operator_id is not None and operator_name is None:
        notes.append(f"operator id {operator_id} not in config/operators.toml (header rolename {role_name!r})")
    if ids.operator_matches_role(operator_id, role_name) is False:
        notes.append(f"decoded operator {operator_name!r} disagrees with header rolename {role_name!r}")

    side = hp.side if hp is not None else None
    if side == "Defense":
        spawn = site  # defenders spawn on the defended site (oracle convention)
    else:
        spawn = record.spawn if record is not None and record.spawn else None

    entry: dict[str, Any] = {
        "id": player_id,
        "profileID": record.profile_id if record else None,
        "username": record.username if record else (hp.name if hp is not None else None),
        "teamIndex": hp.team if hp is not None else None,
        "operator": {"name": operator_name, "id": operator_id},
    }
    if hp is not None:
        entry.update(
            {
                "heroName": hp.hero_name,
                "alliance": hp.alliance,
                "roleImage": hp.role_image,
                "roleName": hp.role_name,
                "rolePortrait": hp.role_portrait,
            }
        )
    entry["spawn"] = spawn
    return entry


def _defuser_feedback(
    action: DefuserAction, username: str | None, clock: _Clock, rooms: _Rooms
) -> list[tuple[int, dict[str, Any]]]:
    base = "DefuserPlant" if action.kind == "plant" else "DefuserDisable"
    owner = action.owner_entity_id
    out: list[tuple[int, dict[str, Any]]] = []
    start = _feedback(
        f"{base}Start", username, clock.at(action.start_offset),
        room=rooms.at(owner, action.start_offset),
    )
    if start:
        out.append((action.start_offset, start))
    if action.completion_offset is not None:
        done = _feedback(
            f"{base}Complete", username, clock.at(action.completion_offset),
            room=rooms.at(owner, action.completion_offset),
        )
        if done:
            out.append((action.completion_offset, done))
    return out


def _stats(
    players: list[dict[str, Any]],
    kills: tuple[Any, ...],
    rows: dict[int, ScoreboardRow],
    by_player_id: dict[int, PlayerRecord],
    winner: int | None,
) -> list[dict[str, Any]]:
    kill_count = Counter(k.killer_username for k in kills)
    headshots = Counter(k.killer_username for k in kills if k.headshot)
    died = {k.target_username for k in kills}
    team_of = {p["username"]: p.get("teamIndex") for p in players if p.get("username")}
    clutch = _one_vs_x([(k.killer_username, k.target_username) for k in kills], team_of, winner)
    out: list[dict[str, Any]] = []
    for player in players:
        name = player.get("username")
        record = by_player_id.get(player.get("id"))
        row = rows.get(record.entity_id) if record is not None and record.entity_id is not None else None
        entry: dict[str, Any] = {
            "username": name,
            "score": row.round_delta("score") if row else None,
            "kills": kill_count[name],
            "died": name in died,
            "assists": row.round_delta("assists") if row else None,
            "headshots": headshots[name],
            "headshotPercentage": _percentage(headshots[name], kill_count[name]),
        }
        if clutch.get(name):
            entry["1vX"] = clutch[name]
        if row is not None:
            entry["scoreboard"] = {
                "cumulative": dict(row.last),
                "round": {
                    name_: row.round_delta(name_)
                    for name_ in ("kills", "deaths", "assists", "score")
                    if row.round_delta(name_) is not None
                },
            }
        out.append(entry)
    return out


def _health_events(
    snapshots: tuple[HealthSnapshot, ...],
    clock: _Clock,
    rooms: _Rooms,
    username_of: Any,
    shots: tuple[Shot, ...] = (),
    side_of: Any = None,
) -> tuple[list[dict[str, Any]], list[tuple[int, dict[str, Any]]]]:
    """Hits, heals, revives, downs and deaths from health snapshots.

    The first snapshot that gives a player hp is the spawn and produces no event.
    Damage events name the probable attacker (nearest enemy shot before the hit,
    decoder/weapons.py) when *shots* and *side_of* are given.
    Returns (healthEvents, DBNO feedback entries).
    """
    events: list[dict[str, Any]] = []
    feedback: list[tuple[int, dict[str, Any]]] = []
    previous: dict[int, HealthSnapshot] = {}
    spawned: set[int] = set()
    for snap in snapshots:
        player = snap.player_entity_id
        before = previous.get(player)
        previous[player] = snap
        if player not in spawned:
            if snap.hp:
                spawned.add(player)
            continue
        seconds = clock.at(snap.offset)
        if seconds is None or before is None:
            continue
        username = username_of(player)
        common = {
            "username": username,
            "time": _clock(seconds),
            "timeInSeconds": seconds,
            "phase": clock.phase(snap.offset),
            "room": rooms.at(player, snap.offset),
        }
        state_after = STATE_NAMES.get(snap.state) if snap.state is not None else None
        if before.hp is not None and snap.hp is not None and snap.hp != before.hp:
            attribution: HitAttribution | None = None
            if snap.hp < before.hp:
                kind = "damage"
                if shots and side_of is not None:
                    attribution = attribute_hits([(snap.offset, player)], shots, side_of)[0]
            elif before.state == STATE_DOWN and snap.state not in (STATE_DOWN, STATE_DEAD) and snap.hp > 0:
                kind = "revive"
            else:
                kind = "heal"
            events.append(
                {
                    "kind": kind,
                    **common,
                    "hpBefore": before.hp,
                    "hpAfter": snap.hp,
                    "amount": abs(snap.hp - before.hp),
                    "state": state_after,
                    **(
                        {
                            "attacker": username_of(attribution.attacker_entity_id),
                            "attribution": attribution.confidence,
                            "attackerCandidates": [username_of(e) for e in attribution.candidates],
                        }
                        if kind == "damage" and attribution is not None
                        else {}
                    ),
                }
            )
        if snap.state != before.state:
            if snap.state == STATE_DOWN:
                events.append({"kind": "down", **common, "hpAfter": snap.hp, "state": state_after})
                entry = _feedback("Downed", username, seconds, room=common["room"])
                if entry:
                    feedback.append((snap.offset, entry))
            elif before.state == STATE_DOWN and snap.state != STATE_DEAD and (snap.hp or 0) > 0:
                entry = _feedback("Revived", username, seconds, room=common["room"])
                if entry:
                    feedback.append((snap.offset, entry))
            elif snap.state == STATE_DEAD:
                events.append({"kind": "dead", **common, "hpAfter": snap.hp, "state": state_after})
    return events, feedback


def _reinforcements(pool: tuple[Any, ...], clock: _Clock) -> dict[str, Any]:
    """Team reinforcement pool: each change with clock, plus the net count used."""
    changes: list[dict[str, Any]] = []
    previous: int | None = None
    used = 0
    for write in pool:
        if previous is not None and write.remaining != previous:
            seconds = clock.at(write.offset)
            if seconds is not None:
                changes.append(
                    {
                        "time": _clock(seconds),
                        "timeInSeconds": seconds,
                        "phase": clock.phase(write.offset),
                        "remaining": write.remaining,
                    }
                )
            used += previous - write.remaining
        previous = write.remaining
    return {"start": pool[0].remaining if pool else None, "used": used, "changes": changes}


def _gadget_events(
    counts: tuple[Any, ...], clock: _Clock, rooms: _Rooms, username_of: Any
) -> list[dict[str, Any]]:
    """A count decrease on a player's gadget slot = one use (see decoder/utility.py)."""
    out: list[dict[str, Any]] = []
    last: dict[tuple[int, str], int] = {}
    for count in counts:
        key = (count.player_entity_id, count.slot)
        before = last.get(key)
        last[key] = count.remaining
        if before is None or count.remaining >= before:
            continue
        seconds = clock.at(count.offset)
        if seconds is None:
            continue
        out.append(
            {
                "username": username_of(count.player_entity_id),
                "slot": count.slot,
                "used": before - count.remaining,
                "remaining": count.remaining,
                "time": _clock(seconds),
                "timeInSeconds": seconds,
                "phase": clock.phase(count.offset),
                "room": rooms.at(count.player_entity_id, count.offset),
            }
        )
    return out



def _shot_events(
    shots: tuple[Shot, ...], clock: _Clock, rooms: _Rooms, username_of: Any
) -> list[dict[str, Any]]:
    """One entry per magazine decrease (decoder/weapons.py); ``rounds`` = size of the decrease."""
    out: list[dict[str, Any]] = []
    for shot in shots:
        seconds = clock.at(shot.offset)
        if seconds is None:
            continue
        out.append(
            {
                "username": username_of(shot.player_entity_id),
                "rounds": shot.rounds,
                "time": _clock(seconds),
                "timeInSeconds": seconds,
                "phase": clock.phase(shot.offset),
                "room": rooms.at(shot.player_entity_id, shot.offset),
            }
        )
    return out


def _deployable_events(
    writes: tuple[Any, ...], clock: _Clock, rooms: _Rooms, username_of: Any
) -> list[dict[str, Any]]:
    """Player-owned deployables entering ``deployed`` or ``removed`` (decoder/deployables.py)."""
    out: list[dict[str, Any]] = []
    last: dict[int, int] = {}
    for write in writes:
        before = last.get(write.entity_id)
        last[write.entity_id] = write.state
        if write.kind not in PLAYER_KINDS or write.state == before:
            continue
        if write.state == STATE_DEPLOYED:
            event = "deployed"
        elif write.state == STATE_REMOVED and before == STATE_DEPLOYED:
            event = "removed"
        else:
            continue
        seconds = clock.at(write.offset)
        if seconds is None:
            continue
        out.append(
            {
                "username": username_of(write.owner_entity_id),
                "kind": write.kind,
                "slot": write.slot,
                "event": event,
                "time": _clock(seconds),
                "timeInSeconds": seconds,
                "phase": clock.phase(write.offset),
                "room": rooms.at(write.owner_entity_id, write.offset),
            }
        )
    return out


def derive_win_condition(
    side: str | None,
    plant_done: bool,
    disable_done: bool,
    opponents_dead: bool,
    round_end: dict[str, Any] | None,
) -> str | None:
    """Win condition of the winning team, DERIVED from decoded events.

    The header carries no win condition, so the names of the reference parser
    are reproduced from what is decoded: a completed defuse, every opponent in
    the kill feed, a completed plant that was never disabled, or a defence that
    lasted until the action clock ran out. Anything else stays ``None`` (shown
    as unknown) rather than guessed.
    """
    if side == "Defense" and disable_done:
        return "DisabledDefuser"
    if opponents_dead:
        return "KilledOpponents"
    if side == "Attack" and plant_done and not disable_done:
        return "DefusedBomb"
    if (
        side == "Defense"
        and not plant_done
        and round_end
        and round_end.get("phase") == "action"
        and round_end.get("timeInSeconds") == 0
    ):
        return "Time"
    return None


def _reinforcement_events(
    attributions: tuple[Any, ...],
    clock: _Clock,
    position_at: Callable[[int, float], dict[str, float] | None],
    username_of: Any,
) -> list[dict[str, Any]]:
    """Who placed a reinforcement - by the interaction end after the pool drop.

    `decoder/interactions.attribute_reinforcements` names the defender whose
    interaction component was reset nearest after the team pool write
    (``probable``; ``ambiguous`` when another defender's end is in the window
    too, candidates listed nearest first). The place is the defender's position
    at the decrement on the estimated movement clock.
    """
    out: list[dict[str, Any]] = []
    for item in attributions:
        seconds = clock.at(item.offset)
        elapsed = clock.elapsed_action(item.offset)
        player = item.player_entity_id
        out.append(
            {
                "time": _clock(seconds) if seconds is not None else None,
                "timeInSeconds": seconds,
                "phase": clock.phase(item.offset),
                "remaining": item.remaining,
                "username": username_of(player) if player is not None else None,
                "candidates": [username_of(p) for p in item.candidates],
                "confidence": item.confidence,
                "position": position_at(player, elapsed) if player is not None and elapsed is not None else None,
            }
        )
    return out


def _position_lookup(
    positions: dict[int, list[Any]], pawn_of: dict[int, int], estimate: Callable[[int], float | None]
) -> Callable[[int, float], dict[str, float] | None]:
    """player, elapsed seconds -> nearest position sample on the estimated clock."""
    times: dict[int, tuple[list[float], list[Any]]] = {}

    def lookup(player: int, elapsed: float) -> dict[str, float] | None:
        pawn = pawn_of.get(player)
        samples = positions.get(pawn) if pawn is not None else None
        if not samples:
            return None
        if player not in times:
            ts: list[float] = []
            kept: list[Any] = []
            for sample in samples:
                t = estimate(sample.offset)
                if t is not None and (not ts or t >= ts[-1]):
                    ts.append(t)
                    kept.append(sample)
            times[player] = (ts, kept)
        ts, kept = times[player]
        if not ts:
            return None
        index = bisect.bisect_left(ts, elapsed)
        best = None
        for candidate in (index - 1, index):
            if 0 <= candidate < len(ts) and (best is None or abs(ts[candidate] - elapsed) < abs(ts[best] - elapsed)):
                best = candidate
        if best is None or abs(ts[best] - elapsed) > 15.0:
            return None
        sample = kept[best]
        return {"x": round(sample.x, 2), "y": round(sample.y, 2), "z": round(sample.z, 2)}

    return lookup


def _magazine_events(magazines: tuple[Any, ...], clock: _Clock, username_of: Any) -> list[dict[str, Any]]:
    """Magazine writes per player: rounds loaded after each write, reloads marked.

    Weapons are numbered per player in order of first appearance (the file does
    not say which slot a weapon entity belongs to).
    """
    index: dict[tuple[int, int], int] = {}
    out: list[dict[str, Any]] = []
    for m in magazines:
        key = (m.player_entity_id, m.weapon_entity_id)
        if key not in index:
            index[key] = 1 + sum(1 for k in index if k[0] == m.player_entity_id)
        seconds = clock.at(m.offset)
        out.append(
            {
                "username": username_of(m.player_entity_id),
                "weapon": index[key],
                "time": _clock(seconds) if seconds is not None else None,
                "timeInSeconds": seconds,
                "phase": clock.phase(m.offset),
                "rounds": m.rounds,
                "reload": m.reload,
            }
        )
    return out


def _xyz(position: tuple[float, float, float]) -> dict[str, float]:
    x, y, z = position
    return {"x": round(x, 2), "y": round(y, 2), "z": round(z, 2)}


def _movement(
    data: bytes,
    clock: _Clock,
    records: list[PlayerRecord],
    swaps: tuple[Any, ...],
    ids: GameIds,
    side_of: dict[int, str | None],
    snapshots: tuple[HealthSnapshot, ...],
    username_of: Any,
    notes: list[str],
    ownership: Any = None,
) -> dict[str, Any]:
    """Pawn -> player, position tracks, estimated movement clock, destruction (docs 14)."""
    end = clock.movement_end(len(data))
    spawns = decode_pawn_spawns(data, end)
    # operator names per player, FINAL operator first (attackers' spawn records are
    # written after the preparation swaps), then the initial pick, then the rest
    played: dict[int, list[str]] = {}
    for record in records:
        if record.entity_id is not None:
            played[record.entity_id] = [(ids.operator_name(record.initial_operator_id) or "").upper()]
    for swap in swaps:
        played.setdefault(swap.entity_id, []).append((ids.operator_name(swap.operator_id) or "").upper())
    operators: dict[int, list[str]] = {}
    for entity, names in played.items():
        final, initial = names[-1], names[0]
        middle = [n for n in names[1:-1] if n not in (final, initial)]
        operators[entity] = [final] + ([initial] if initial != final else []) + middle
    positions = decode_positions(data, {s.pawn_entity_id for s in spawns}, end)
    mapping = map_pawns_to_players(
        spawns, ids.operator_by_game_id(), operators, {pawn: len(v) for pawn, v in positions.items()}
    )
    pawn_of = {player: pawn for pawn, player in mapping.items()}
    spawn_of_player: dict[int, PawnSpawn] = {}
    for spawn in spawns:
        player = mapping.get(spawn.pawn_entity_id)
        if player is not None and player not in spawn_of_player:
            spawn_of_player[player] = spawn
    expected = sum(1 for record in records if record.entity_id is not None)
    if len(mapping) < expected:
        notes.append(f"pawn mapping: {len(mapping)} of {expected} players have a position track")

    # --- estimated clock from anchors (docs 14.4) ------------------------------
    anchors: list[Anchor] = []
    first_offset = min((v[0].offset for v in positions.values() if v), default=None)
    if first_offset is not None:
        anchors.append(Anchor(first_offset, float(-_PREP_CLOCK_SECONDS)))  # preparation starts with the first packet
    for pawn, player in mapping.items():
        if side_of.get(player) == "Attack" and positions.get(pawn):
            anchors.append(Anchor(positions[pawn][0].offset, 0.0))
    dead: set[int] = set()
    for snap in snapshots:
        if snap.state != STATE_DEAD or snap.player_entity_id in dead:
            continue
        dead.add(snap.player_entity_id)
        pawn = pawn_of.get(snap.player_entity_id)
        elapsed = clock.elapsed_action(snap.offset)
        if pawn is not None and positions.get(pawn) and elapsed is not None:
            anchors.append(Anchor(positions[pawn][-1].offset, elapsed))
    end_info = clock.round_end()
    last_offset = max((v[-1].offset for v in positions.values() if v), default=None)
    if end_info and end_info["phase"] == "action" and last_offset is not None:
        anchors.append(Anchor(last_offset, float(_ACTION_CLOCK_SECONDS - end_info["timeInSeconds"])))
    movement_clock = MovementClock(anchors)

    def estimate(offset: int) -> float | None:
        value = movement_clock.elapsed(offset)
        return round(value, 1) if value is not None else None

    # --- tracks, about one sample per estimated second -------------------------
    tracks: list[dict[str, Any]] = []
    for pawn, player in sorted(mapping.items(), key=lambda item: item[0]):
        samples = positions.get(pawn) or []
        kept: list[dict[str, Any]] = []
        last_t: float | None = None
        stride = max(1, len(samples) // 240)
        for index, sample in enumerate(samples):
            t = estimate(sample.offset)
            keep = index == len(samples) - 1
            if t is None:
                keep = keep or index % stride == 0
            elif last_t is None or t - last_t >= 1.0:
                keep = True
            if keep:
                kept.append({"t": t, "x": round(sample.x, 2), "y": round(sample.y, 2), "z": round(sample.z, 2)})
                last_t = t if t is not None else last_t
        tracks.append(
            {
                "username": username_of(player),
                "pawnEntity": pawn,
                "sampleCount": len(samples),
                "samples": kept,
            }
        )

    # --- destruction: who hit which panel where (docs 14.5) --------------------
    world = decode_world_objects(data, end)
    destruction: list[dict[str, Any]] = []
    for update in decode_destruction(data, frozenset(mapping), end):
        panel = world.get(update.entity_id)
        destruction.append(
            {
                "username": username_of(mapping[update.pawn_entity_id]) if update.pawn_entity_id else None,
                "large": update.large,
                "panel": _xyz(panel.position) if panel else None,
                "t": estimate(update.offset),
            }
        )
    first_position = {
        player: (positions[pawn][0].x, positions[pawn][0].y, positions[pawn][0].z)
        for pawn, player in mapping.items()
        if positions.get(pawn)
    }
    defenders = frozenset(p for p, side in side_of.items() if side == "Defense")
    ends = decode_interaction_ends(data, frozenset(side_of), ownership)
    reinforcement_events = _reinforcement_events(
        attribute_reinforcements(decode_reinforcement_pool(data), ends, defenders),
        clock,
        _position_lookup(positions, pawn_of, estimate),
        username_of,
    )
    return {
        "spawn_of_player": spawn_of_player,
        "first_position": first_position,
        "tracks": tracks,
        "destruction": destruction,
        "reinforcement_events": reinforcement_events,
        "clock": {
            "kind": "estimated",
            "anchors": len(movement_clock.anchors),
            "usable": movement_clock.usable,
            "note": "elapsed seconds interpolated by payload offset between anchors (attacker spawn, deaths, round end); not a tick",
        },
    }
