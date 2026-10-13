"""Typed view over the uncompressed header props (stage S3).

The props stream (`container.py`) is a flat key/value list. Most keys occur once;
the per-player keys repeat, one group per player, interleaved with match keys
(measured: ``id`` and ``playlistcategory`` can sit between player groups). A
player group starts at ``playerid``.

VERIFIED on the 27-file corpus (docs/REPLAY_FORMAT.md section 11.2):

* ``playerid`` equals the numeric player id inside the payload's player table
  (270/270), so it is the stable header<->payload join key. Usernames are not:
  68/270 header names differ from the payload name (renames).
* ``team`` equals the reference parser's ``teamIndex`` (270/270).
* ``alliance`` is the side: ``3`` = attack, ``4`` = defense (270/270).
* ``rolename`` is the operator the player ends preparation on, i.e. the initial
  pick with every operator swap applied (270/270 against our own decode).
* ``startingteamscore*`` / ``teamscore*`` are the scores before / after this
  round; exactly one team gains one point per round (27/27).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone

from .container import RecContainer

#: Header ``alliance`` values, measured 135/135 each.
ALLIANCE_ATTACK = 3
ALLIANCE_DEFENSE = 4

_PLAYER_KEYS = (
    "playerid",
    "profileid",  # header field since Y11S3
    "playername",
    "team",
    "heroname",
    "alliance",
    "roleimage",
    "rolename",
    "roleportrait",
)


def _int(value: str | None) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(value)
    except ValueError:
        return None


@dataclass(frozen=True)
class HeaderPlayer:
    """One player group from the header."""

    index: int
    player_id: int | None
    name: str | None
    team: int | None
    hero_name: int | None
    alliance: int | None
    role_image: int | None
    role_name: str | None
    role_portrait: int | None

    @property
    def side(self) -> str | None:
        if self.alliance == ALLIANCE_ATTACK:
            return "Attack"
        if self.alliance == ALLIANCE_DEFENSE:
            return "Defense"
        return None


@dataclass(frozen=True)
class MatchHeader:
    """Typed header of one round file."""

    game_version: str | None
    code_version: int | None
    timestamp: str | None
    match_type_id: int | None
    world_id: int | None
    recording_player_id: int | None
    recording_profile_id: str | None
    additional_tags: str | None
    gamemode_id: int | None
    rounds_per_match: int | None
    rounds_per_match_overtime: int | None
    round_number: int | None
    overtime_round_number: int | None
    team_names: tuple[str, str]
    starting_scores: tuple[int | None, int | None]
    scores: tuple[int | None, int | None]
    match_result: int | None
    gm_settings: tuple[int, ...]
    playlist_category: int | None
    match_id: str | None
    players: tuple[HeaderPlayer, ...] = field(default_factory=tuple)

    def player_by_id(self, player_id: int | None) -> HeaderPlayer | None:
        if player_id is None:
            return None
        for player in self.players:
            if player.player_id == player_id:
                return player
        return None

    def team_side(self, team: int) -> str | None:
        """Side of a team from its players' alliance (None when inconsistent)."""
        sides = {p.side for p in self.players if p.team == team and p.side}
        return sides.pop() if len(sides) == 1 else None

    def round_winner(self) -> int | None:
        """Team whose score rose by exactly one in this round, if unambiguous."""
        gained = [
            index
            for index in (0, 1)
            if self.scores[index] is not None
            and self.starting_scores[index] is not None
            and self.scores[index] - self.starting_scores[index] == 1
        ]
        return gained[0] if len(gained) == 1 else None


def _timestamp(raw: str | None) -> str | None:
    """``2025-06-04-00-16-02`` -> ``2025-06-04T00:16:02Z`` (header time is UTC)."""
    if not raw:
        return None
    try:
        parsed = datetime.strptime(raw, "%Y-%m-%d-%H-%M-%S").replace(tzinfo=timezone.utc)
    except ValueError:
        return None
    return parsed.strftime("%Y-%m-%dT%H:%M:%SZ")


def decode_header(container: RecContainer) -> MatchHeader:
    """Build the typed header from the container's props."""
    props = container.props
    players: list[dict[str, str]] = []
    gm_settings: list[int] = []
    for pair in container.props_pairs:
        if pair.key == "playerid":
            players.append({"playerid": pair.value})
        elif pair.key in _PLAYER_KEYS and players:
            players[-1].setdefault(pair.key, pair.value)
        elif pair.key == "gmsetting":
            value = _int(pair.value)
            if value is not None:
                gm_settings.append(value)

    header_players = tuple(
        HeaderPlayer(
            index=index,
            player_id=_int(raw.get("playerid")),
            name=raw.get("playername"),
            team=_int(raw.get("team")),
            hero_name=_int(raw.get("heroname")),
            alliance=_int(raw.get("alliance")),
            role_image=_int(raw.get("roleimage")),
            role_name=raw.get("rolename"),
            role_portrait=_int(raw.get("roleportrait")),
        )
        for index, raw in enumerate(players)
    )
    return MatchHeader(
        game_version=props.get("version"),
        code_version=_int(props.get("code")),
        timestamp=_timestamp(props.get("datetime")),
        match_type_id=_int(props.get("matchtype")),
        world_id=_int(props.get("worldid")),
        recording_player_id=_int(props.get("recordingplayerid")),
        recording_profile_id=props.get("recordingprofileid"),
        additional_tags=props.get("additionaltags"),
        gamemode_id=_int(props.get("gamemodeid")),
        rounds_per_match=_int(props.get("roundspermatch")),
        rounds_per_match_overtime=_int(props.get("roundspermatchovertime")),
        round_number=_int(props.get("roundnumber")),
        overtime_round_number=_int(props.get("overtimeroundnumber")),
        team_names=(props.get("teamname0", ""), props.get("teamname1", "")),
        starting_scores=(
            _int(props.get("startingteamscore0")),
            _int(props.get("startingteamscore1")),
        ),
        scores=(_int(props.get("teamscore0")), _int(props.get("teamscore1"))),
        match_result=_int(props.get("matchresult")),
        gm_settings=tuple(gm_settings),
        playlist_category=_int(props.get("playlistcategory")),
        match_id=props.get("id"),
        players=header_players,
    )
