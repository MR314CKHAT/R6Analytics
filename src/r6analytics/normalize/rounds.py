"""Raw payload -> normalized `RoundInfo` (parser-independent).

Match-level context lives in `context.py`, side resolution in `sides.py`; this module
builds the round itself. Round *outcome* is not read from the payload's `won` flag -
it needs the match-level score sequence, which is `derive_outcomes()` at the bottom.

Team membership bug fixed here: a player entry without a usable `teamIndex` used to
fall back to team 0 silently (inheriting that team's side). It now gets
`team_index = -1`, `Side.UNKNOWN` and a `Flag.TEAM_INDEX_MISSING`, so the anomaly is
visible instead of misattributing the player.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Any, Sequence

from ..config.models import Config
from ..model.entities import (
    OperatorSwapFact,
    PlayerRound,
    RoundInfo,
    RoundOutcome,
    Side,
    TeamRound,
)
from ..model.ids import player_id as make_player_id, round_id as make_round_id
from ..model.quality import Flag, QualityReport, Severity
from .context import as_int, match_context, obj_id, obj_name
from .operators import OperatorKnowledge
from .sides import resolve_sides

_MISSING_TEAM_INDEX = -1


def build_round_info(
    payload: dict[str, Any],
    source_path: Path,
    knowledge: OperatorKnowledge,
    config: Config,
    quality: QualityReport,
) -> RoundInfo:
    """Normalize one raw round payload into a `RoundInfo`."""
    context = match_context(payload)
    round_number = as_int(payload.get("roundNumber")) or 0
    round_id_value = make_round_id(context.match_id, round_number)

    sides = resolve_sides(payload, knowledge, quality, scope=round_id_value)

    swaps_by_username: dict[str, list[OperatorSwapFact]] = {}
    for update in payload.get("matchFeedback") or []:
        if obj_name(update.get("type")) != "OperatorSwap":
            continue
        username = str(update.get("username", ""))
        clock = update.get("timeInSeconds")
        operator_name = obj_name(update.get("operator"))
        if not username or operator_name is None or not isinstance(clock, (int, float)):
            continue
        swaps_by_username.setdefault(username, []).append(
            OperatorSwapFact(
                clock_seconds_remaining=float(clock),
                operator_name=operator_name,
                operator_id=obj_id(update.get("operator")),
            )
        )

    players: list[PlayerRound] = []
    unresolved_operators = 0
    missing_team_index = 0
    for index, entry in enumerate(payload.get("players") or []):
        operator_name = obj_name(entry.get("operator"))
        raw_team_index = as_int(entry.get("teamIndex"))
        if raw_team_index is None:
            team_index = _MISSING_TEAM_INDEX
            missing_team_index += 1
            side = Side.UNKNOWN
        else:
            team_index = raw_team_index
            side = sides.get(team_index, Side.UNKNOWN)
        username = str(entry.get("username") or entry.get("playername") or "")
        profile = entry.get("profileID")
        players.append(
            PlayerRound(
                player_id=make_player_id(profile if isinstance(profile, str) else None, entry.get("id")),
                username=username,
                list_index=index,
                team_index=team_index,
                side=side,
                operator_name=operator_name,
                operator_id=obj_id(entry.get("operator")),
                spawn=str(entry.get("spawn")) if entry.get("spawn") else None,
                profile_id=str(profile) if isinstance(profile, str) and profile else None,
                swaps=tuple(swaps_by_username.get(username, ())),
            )
        )
        if operator_name is None:
            unresolved_operators += 1

    if missing_team_index:
        quality.add(
            Flag.TEAM_INDEX_MISSING,
            f"{missing_team_index} player(s) without a usable teamIndex; side is unknown "
            "and they are excluded from team membership",
            scope=round_id_value,
            severity=Severity.ERROR,
            count=missing_team_index,
        )

    expected = config.quality.expected_players_per_round
    if len(players) != expected:
        quality.add(
            Flag.INCOMPLETE_ROSTER,
            f"expected {expected} players, payload has {len(players)}",
            scope=round_id_value,
            expected=expected,
            actual=len(players),
        )
    if unresolved_operators:
        quality.add(
            Flag.OPERATOR_MISSING,
            f"{unresolved_operators} player(s) without an operator name",
            scope=round_id_value,
        )

    teams: list[TeamRound] = []
    for index, team in enumerate(payload.get("teams") or []):
        win_condition = team.get("winCondition")
        teams.append(
            TeamRound(
                index=index,
                name=str(team.get("name", "")),
                side=sides.get(index, Side.UNKNOWN),
                score_after_round=as_int(team.get("score")),
                starting_score=as_int(team.get("startingScore")),
                won_flag=bool(team.get("won")),
                win_condition=str(win_condition) if win_condition else None,
                players=tuple(p for p in players if p.team_index == index),
            )
        )

    if teams and sum(1 for t in teams if t.won_flag) != 1:
        quality.add(
            Flag.TEAM_WON_FLAG_AMBIGUOUS,
            "the payload's per-team 'won' flag does not identify exactly one winner",
            scope=round_id_value,
            won_flags=[t.won_flag for t in teams],
        )
    if teams and not any(t.win_condition for t in teams):
        quality.add(
            Flag.WIN_CONDITION_MISSING,
            "no win condition reported for this round",
            scope=round_id_value,
            severity=Severity.INFO,
        )

    return RoundInfo(
        round_id=round_id_value,
        match_id=context.match_id,
        round_number=round_number,
        overtime_round_number=as_int(payload.get("overtimeRoundNumber")) or 0,
        map_id=context.map_id,
        map_name=context.map_name,
        site=str(payload.get("site")) if payload.get("site") else None,
        gamemode_id=obj_id(payload.get("gamemode")),
        is_bomb=obj_id(payload.get("gamemode")) == 327933806,
        teams=tuple(teams),
        players=tuple(players),
        outcome=RoundOutcome(None, Side.UNKNOWN, None, None, "unavailable", False, "not derived yet"),
        source_path=source_path,
        raw_payload=dict(payload),
    )


def derive_outcomes(
    rounds: Sequence[RoundInfo], quality: QualityReport
) -> tuple[RoundInfo, ...]:
    """Derive each round's winner from score deltas.

    Primary source is the round's own score delta (``startingScore`` -> ``score``,
    both read from the header): measured on the corpus, every round exactly one
    team gains exactly one point. When a payload lacks starting scores, the delta
    against the previous round of the match is used instead. `winCondition` is only
    a last-resort fallback; the payload's `won` flag never decides anything.
    """
    ordered = sorted(rounds, key=lambda r: (r.round_number, r.overtime_round_number))
    out: list[RoundInfo] = []
    previous: dict[int, int] | None = None

    for round_info in ordered:
        scores = {
            t.index: (t.score_after_round if t.score_after_round is not None else 0)
            for t in round_info.teams
        }
        winner_index: int | None = None
        source = "unavailable"
        confident = False
        note = ""

        starts = {t.index: t.starting_score for t in round_info.teams}
        if scores and all(v is not None for v in starts.values()) and all(
            t.score_after_round is not None for t in round_info.teams
        ):
            own_deltas = {i: scores[i] - (starts[i] or 0) for i in scores}
            gained = [i for i, delta in own_deltas.items() if delta == 1]
            if len(gained) == 1 and all(delta in (0, 1) for delta in own_deltas.values()):
                winner_index, source, confident = gained[0], "score_delta", True
                note = f"this round's score delta {own_deltas} (starting score -> final score)"

        if winner_index is None and previous is None:
            non_zero = [i for i, s in scores.items() if s > 0]
            if len(non_zero) == 1 and len(scores) > 1:
                winner_index, source, confident = non_zero[0], "score_delta", True
                note = "first observed round: derived from the cumulative score split"
            else:
                note = f"first observed round, score split {scores} is not conclusive"
        elif winner_index is None and previous is not None:
            deltas = {i: scores[i] - previous.get(i, 0) for i in scores}
            increased = [i for i, delta in deltas.items() if delta == 1]
            if len(increased) == 1:
                winner_index, source, confident = increased[0], "score_delta", True
            else:
                note = f"score deltas not conclusive: {deltas}"

        if winner_index is None:
            condition_team = next((t.index for t in round_info.teams if t.win_condition), None)
            if condition_team is not None:
                winner_index, source, confident = condition_team, "win_condition", True
                note = "fallback: only one team reports a win condition"
            else:
                quality.add(
                    Flag.OUTCOME_UNRELIABLE,
                    "round outcome could not be established from scores or win condition",
                    scope=round_info.round_id,
                    severity=Severity.ERROR,
                    scores=scores,
                )

        winner_team = round_info.team(winner_index) if winner_index is not None else None
        outcome = RoundOutcome(
            winner_team_index=winner_index,
            winner_side=winner_team.side if winner_team else Side.UNKNOWN,
            loser_team_index=(
                next((t.index for t in round_info.teams if t.index != winner_index), None)
                if winner_index is not None
                else None
            ),
            win_condition=next((t.win_condition for t in round_info.teams if t.win_condition), None),
            source=source,
            confident=confident,
            note=note,
        )
        if source == "score_delta":
            quality.add(
                Flag.OUTCOME_FROM_SCORE_DELTA,
                "round winner derived from the cumulative match score delta (not from the won flag)",
                scope=round_info.round_id,
                severity=Severity.INFO,
            )
        out.append(replace(round_info, outcome=outcome))
        previous = dict(scores)
    return tuple(out)


