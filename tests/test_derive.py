"""Derive-layer tests: trades, phase spans, spatial seam.

Events are built SYNTHETICALLY here (explicit test data). The kill-feed mapping
mirrors the real one: KILL carries the killer in `player_id` and the victim in
`related_player_ids`.
"""

from __future__ import annotations

from pathlib import Path

from r6analytics.config.loader import load_config
from r6analytics.derive import derive_phases, derive_trades, spatial_summary
from r6analytics.derive.spatial import SpatialQuery, position_decoder_status
from r6analytics.model.entities import Side
from r6analytics.model.events import ClockPhase, EventKind, NormalizedEvent
from r6analytics.model.facts import CapabilityStatus, Confidence, Provenance, SourceRef
from r6analytics.model.quality import QualityReport
from r6analytics.normalize.operators import load_operator_knowledge
from r6analytics.normalize.primitive_events import build_events
from r6analytics.normalize.rounds import build_round_info, derive_outcomes

CFG = load_config()
KNOWLEDGE = load_operator_knowledge()

ATTACKERS = ("Thermite", "Ash", "Thatcher", "Iq", "Sledge")
DEFENDERS = ("Smoke", "Mute", "Bandit", "Jager", "Castle")


def payload(
    scores: tuple[int, int] = (1, 0),
    round_number: int = 1,
    feedback: list[dict] | None = None,
) -> dict:
    players = []
    for i, op in enumerate(ATTACKERS):
        players.append(
            {"username": f"atk{i}", "profileID": f"p-atk-{i}", "teamIndex": 1,
             "operator": {"name": op, "id": 100 + i}, "spawn": "Main Gate"}
        )
    for i, op in enumerate(DEFENDERS):
        players.append(
            {"username": f"def{i}", "profileID": f"p-def-{i}", "teamIndex": 0,
             "operator": {"name": op, "id": 200 + i}, "spawn": "LOCKERS"}
        )
    return {
        "matchID": "MATCH-T", "gameVersion": "Y10S1_Alpha02", "codeVersion": 9000883,
        "roundNumber": round_number, "overtimeRoundNumber": 0,
        "map": {"name": "ClubHouse", "id": 9},
        "gamemode": {"name": "Bomb", "id": 327933806},
        "site": "2F Cash Room, 2F CCTV Room",
        "players": players,
        "teams": [
            {"name": "T0", "role": "Defense", "score": scores[0], "startingScore": 0},
            {"name": "T1", "role": "Attack", "score": scores[1], "startingScore": 0},
        ],
        "matchFeedback": feedback or [],
    }


def make_round(
    scores: tuple[int, int] = (1, 0),
    round_number: int = 1,
    feedback: list[dict] | None = None,
):
    quality = QualityReport()
    built = build_round_info(
        payload(scores, round_number, feedback), Path("synthetic.rec"),
        KNOWLEDGE, CFG, quality,
    )
    (outcome,) = derive_outcomes((built,), quality)
    return outcome, quality


def kill_event(
    seq: int,
    killer: str,
    victim: str,
    clock: float,
    phase: ClockPhase,
    killer_room: str | None = None,
    victim_room: str | None = None,
) -> NormalizedEvent:
    """Synthetic KILL event with the real mapping: player_id=killer, related=victim."""
    return NormalizedEvent(
        event_id=f"syn:R01:kill#{seq:04d}",
        round_id="syn:R01",
        kind=EventKind.KILL,
        sequence=seq,
        source=SourceRef(kind="parser_event", detail="matchFeedback"),
        provenance=Provenance.SYNTHETIC,
        confidence=Confidence.OBSERVED,
        capability=CapabilityStatus.VERIFIED,
        clock_seconds_remaining=clock,
        phase=phase,
        player_id=killer,
        related_player_ids=(victim,),
        value={
            "killer_username": killer,
            "victim_username": victim,
            "headshot": False,
            "killer_room": killer_room,
            "victim_room": victim_room,
        },
    )


def test_trade_detected_within_window() -> None:
    round_info, _ = make_round()
    atk0 = round_info.players[5].player_id   # attacker 0
    def0 = round_info.players[0].player_id   # defender 0
    atk1 = round_info.players[6].player_id   # attacker 1 (trades back)
    events = (
        kill_event(0, def0, atk0, 120.0, ClockPhase.ACTION),   # def0 kills atk0
        kill_event(1, atk1, def0, 115.0, ClockPhase.ACTION),   # atk1 trades after 5 s
    )
    trades = derive_trades(round_info, events, CFG.trade)
    assert len(trades) == 1
    trade = trades[0]
    assert trade.value["delay_seconds"] == 5.0
    assert trade.value["traded_player"] == def0
    assert trade.value["trader"] == atk1
    assert trade.method.rule_id == "kill_trade_window"
    assert trade.method.thresholds["window_seconds"] == "trade.window_seconds"
    assert "UNVALIDATED" in trade.detail


def test_trade_absent_outside_window() -> None:
    round_info, _ = make_round()
    atk0 = round_info.players[5].player_id
    def0 = round_info.players[0].player_id
    atk1 = round_info.players[6].player_id
    # window is 5 s (owner's rule); 6 s later must NOT count
    events = (
        kill_event(0, def0, atk0, 120.0, ClockPhase.ACTION),
        kill_event(1, atk1, def0, 114.0, ClockPhase.ACTION),
    )
    assert derive_trades(round_info, events, CFG.trade) == []


def _trade_rooms(trader_room: str):
    round_info, _ = make_round()
    atk0 = round_info.players[5].player_id
    def0 = round_info.players[0].player_id
    atk1 = round_info.players[6].player_id
    events = (
        kill_event(0, def0, atk0, 120.0, ClockPhase.ACTION, "2F Hallway", "2F Office"),
        kill_event(1, atk1, def0, 117.0, ClockPhase.ACTION, trader_room, "2F Hallway"),
    )
    return round_info, events


def test_trade_reports_room_proximity() -> None:
    round_info, events = _trade_rooms("2F Office")  # C stands where A died
    (trade,) = derive_trades(round_info, events, CFG.trade)
    assert trade.value["proximity"] == "same_room"
    assert trade.value["original_victim"] == round_info.players[5].player_id
    round_info, events = _trade_rooms("1F Lobby")
    (trade,) = derive_trades(round_info, events, CFG.trade)
    assert trade.value["proximity"] == "other_room"


def test_require_same_room_drops_distant_trades() -> None:
    import dataclasses

    strict = dataclasses.replace(CFG.trade, require_same_room=True)
    round_info, events = _trade_rooms("1F Lobby")
    assert derive_trades(round_info, events, strict) == []
    round_info, events = _trade_rooms("2F Hallway")  # C in B's room
    assert len(derive_trades(round_info, events, strict)) == 1


def test_trade_requires_revenge_on_original_killer() -> None:
    round_info, _ = make_round()
    atk0 = round_info.players[5].player_id
    def0 = round_info.players[0].player_id
    def1 = round_info.players[1].player_id
    atk2 = round_info.players[7].player_id
    # atk2 kills def1 (unrelated death), not the original killer def0
    events = (
        kill_event(0, def0, atk0, 120.0, ClockPhase.ACTION),
        kill_event(1, atk2, def1, 116.0, ClockPhase.ACTION),
    )
    assert derive_trades(round_info, events, CFG.trade) == []


def test_phase_facts_from_clocked_events() -> None:
    round_info, _ = make_round()
    events = (
        kill_event(0, "x", "y", 40.0, ClockPhase.PREPARATION),
        kill_event(1, "a", "b", 150.0, ClockPhase.ACTION),
        kill_event(2, "c", "d", 90.0, ClockPhase.ACTION),
    )
    facts = derive_phases(round_info.round_id, events, CFG.clock)
    kinds = [f.kind for f in facts]
    assert "action_phase_start" in kinds
    assert "preparation_phase_span" in kinds
    assert "first_action_death_proxy" in kinds
    start = next(f for f in facts if f.kind == "action_phase_start")
    assert start.value["clock_seconds_remaining"] == 150.0
    assert start.method.rule_id == "clock_phase_classification"
    proxy = next(f for f in facts if f.kind == "first_action_death_proxy")
    assert "PROXY" in proxy.detail
    assert proxy.confidence is Confidence.MEDIUM


def test_spatial_seam_never_fabricates() -> None:
    queries = [SpatialQuery(kind="player_position", round_id="syn:R01")]
    results = spatial_summary(queries)
    assert len(results) == 1
    assert results[0].available is False
    assert results[0].value is None
    assert "not decoded" in results[0].reason
    status = position_decoder_status()
    assert status["status"] == "unimplemented"
    assert "119886" in status["evidence_data_exists"]

