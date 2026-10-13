"""Trade derivation from the verified kill feed - a documented *interpretation*.

Rule (config [trade]):

    kill#1 (K1 -> V1) is TRADEd when kill#2 (K2 -> V2) happens
        * on the same round,
        * with V2 == K1        (the original killer dies),
        * K2 a teammate of V1  (the victim's team gets the kill back),
        * within `window_seconds` of countdown time after kill#1.

Time axis: `elapsed_action_seconds` (normalize/timeline.py), which stays
monotonic across a plant - the raw countdown restarts at 45 s after a plant, so
`c1 - c2` would be wrong for kills on both sides of it. Events without an elapsed
value (preparation/unknown phase) fall back to the countdown difference and are
only compared with events of the same phase.

Why the window is flagged, not hidden: r6-dissect hardcodes 3 s, a community
analyzer uses 8 s; our default (8 s, config/default.toml) is UNVALIDATED against
human labels. Every derived trade fact therefore repeats the window it used.
Chains longer than `max_trade_chain_length` are not modelled yet.
"""

from __future__ import annotations

from typing import Any

from ..config.models import TradeConfig
from ..model.entities import RoundInfo
from ..model.events import EventKind, NormalizedEvent
from ..model.facts import CapabilityStatus, Confidence, DerivedFact, RuleRef
from ..model.ids import derived_id

_TRADE_RULE = RuleRef(
    rule_id="kill_trade_window",
    description=(
        "Kill B is a trade of kill A when the killer of A dies to a teammate of "
        "A's victim within the configured countdown window after A."
    ),
    thresholds={
        "window_seconds": "trade.window_seconds",
        "require_same_round": "trade.require_same_round",
        "max_trade_chain_length": "trade.max_trade_chain_length",
    },
)


def derive_trades(
    round_info: RoundInfo,
    events: tuple[NormalizedEvent, ...],
    config: TradeConfig,
) -> list[DerivedFact]:
    out: list[DerivedFact] = []
    # payload order is chronological; the sequence number keeps it
    kills = sorted(
        (e for e in events if e.kind is EventKind.KILL and e.clock_seconds_remaining is not None),
        key=lambda e: e.sequence,
    )
    if not kills:
        return out

    side_by_player = {p.player_id: p.side for p in round_info.players}
    # killer id per kill event: player_id is the VICTIM in our DEATH/KILL mapping
    # only for DEATH; for KILL events the killer is in player_id (see primitive_events)
    seq = 0
    for i, first in enumerate(kills):
        killer_1 = first.player_id
        victim_1 = first.related_player_ids[0] if first.related_player_ids else None
        if killer_1 is None or victim_1 is None:
            continue
        for second in kills[i + 1 :]:
            killer_2 = second.player_id
            victim_2 = second.related_player_ids[0] if second.related_player_ids else None
            if killer_2 is None or victim_2 is None:
                continue
            delay = _delay(first, second)
            if delay is None or delay < 0:
                continue
            if delay > config.window_seconds:
                break  # kills are sorted; later kills are even further away
            if victim_2 != killer_1:
                continue
            if side_by_player.get(killer_2) != side_by_player.get(victim_1):
                continue
            out.append(
                DerivedFact(
                    derived_id=derived_id(round_info.round_id, "kill_trade", seq),
                    round_id=round_info.round_id,
                    kind="kill_trade",
                    value={
                        "delay_seconds": delay,
                        "first_kill": first.event_id,
                        "trade_kill": second.event_id,
                        "traded_player": killer_1,
                        "trader": killer_2,
                    },
                    method=_TRADE_RULE,
                    inputs=(first.event_id, second.event_id),
                    confidence=Confidence.MEDIUM,
                    capability=CapabilityStatus.DERIVED,
                    unit="seconds",
                    detail=(
                        f"window={config.window_seconds}s (UNVALIDATED threshold); "
                        "trade is an interpretation of two verified kills, not a "
                        "replay-native event"
                    ),
                )
            )
            seq += 1
            break
    return out


def _delay(first: NormalizedEvent, second: NormalizedEvent) -> float | None:
    """Seconds from *first* to *second* on one consistent clock, else None."""
    if first.elapsed_action_seconds is not None and second.elapsed_action_seconds is not None:
        return second.elapsed_action_seconds - first.elapsed_action_seconds
    if first.phase is second.phase:
        return (first.clock_seconds_remaining or 0.0) - (second.clock_seconds_remaining or 0.0)
    return None
