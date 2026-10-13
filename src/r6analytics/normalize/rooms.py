"""Per-player room paths: where every player was, room by room.

Input: the payload's ``playerRooms`` (own decoder, docs/REPLAY_FORMAT.md 11.7) -
room changes with countdown clock and phase, already cut at each player's death.
Output: one `PlayerRoomPath` per player with

* the path (room, phase, clock, elapsed action time),
* the room the player died in (from the kill feed's ``targetRoom``),
* seconds spent per room during action + post-plant, measured on the monotonic
  ``elapsed_action_seconds`` axis (normalize/timeline.py). A stay ends at the next
  room change, the player's death, or the round end.

Gated by capability ``room_locations``: without it the result is empty - rooms are
never guessed from anything else.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..config.models import ClockConfig
from ..ingest.base import CapabilitySet
from ..model.entities import RoundInfo
from ..model.events import ClockPhase, EventKind, NormalizedEvent

_PHASES = {phase.value: phase for phase in ClockPhase}


@dataclass(frozen=True)
class RoomVisit:
    room: str
    phase: ClockPhase
    clock_seconds_remaining: float
    elapsed_action_seconds: float | None

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "room": self.room,
            "phase": str(self.phase),
            "clock_seconds_remaining": self.clock_seconds_remaining,
        }
        if self.elapsed_action_seconds is not None:
            out["elapsed_action_seconds"] = self.elapsed_action_seconds
        return out


@dataclass(frozen=True)
class PlayerRoomPath:
    player_id: str
    side: str
    path: tuple[RoomVisit, ...]
    death_room: str | None = None
    seconds_in_room: dict[str, float] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "player_id": self.player_id,
            "side": self.side,
            "path": [visit.to_dict() for visit in self.path],
            "death_room": self.death_room,
            "seconds_in_room": dict(self.seconds_in_room),
        }


def _elapsed(
    phase: ClockPhase, clock: float, config: ClockConfig, plant_elapsed: float | None
) -> float | None:
    """Same axis as normalize/timeline.py: action, then post-plant from the plant."""
    if phase is ClockPhase.ACTION and 0 <= clock <= config.action_clock_seconds:
        return float(config.action_clock_seconds) - float(clock)
    if phase is ClockPhase.POST_PLANT and plant_elapsed is not None:
        return plant_elapsed + (float(config.defuse_clock_seconds) - float(clock))
    return None


def build_room_paths(
    round_info: RoundInfo,
    events: tuple[NormalizedEvent, ...],
    capabilities: CapabilitySet,
    config: ClockConfig,
) -> tuple[PlayerRoomPath, ...]:
    if not capabilities.status("room_locations").allows_values:
        return ()
    raw = round_info.raw_payload.get("playerRooms") or []
    if not raw:
        return ()
    plant = next((e for e in events if e.kind is EventKind.DEFUSER_PLANT_COMPLETE), None)
    plant_elapsed = plant.elapsed_action_seconds if plant else None

    death_elapsed: dict[str, float | None] = {}
    death_room: dict[str, str | None] = {}
    for event in events:
        if event.kind is EventKind.KILL and event.related_player_ids:
            victim = event.related_player_ids[0]
            death_elapsed.setdefault(victim, event.elapsed_action_seconds)
            death_room.setdefault(victim, event.value.get("victim_room"))
    end = round_info.raw_payload.get("roundEnd") or {}
    end_phase = _PHASES.get(str(end.get("phase")), ClockPhase.UNKNOWN)
    end_clock = end.get("timeInSeconds")
    round_end_elapsed = (
        _elapsed(end_phase, float(end_clock), config, plant_elapsed)
        if isinstance(end_clock, (int, float))
        else None
    )

    by_username = {p.username: p for p in round_info.players if p.username}
    out: list[PlayerRoomPath] = []
    for entry in raw:
        player = by_username.get(str(entry.get("username") or ""))
        if player is None:
            continue
        visits: list[RoomVisit] = []
        for sample in entry.get("rooms") or []:
            clock = sample.get("timeInSeconds")
            room = sample.get("room")
            if not room or not isinstance(clock, (int, float)):
                continue
            phase = _PHASES.get(str(sample.get("phase")), ClockPhase.UNKNOWN)
            visits.append(
                RoomVisit(room, phase, float(clock), _elapsed(phase, float(clock), config, plant_elapsed))
            )
        stop = (
            death_elapsed[player.player_id]
            if player.player_id in death_elapsed
            else round_end_elapsed
        )
        seconds: dict[str, float] = {}
        timed = [v for v in visits if v.elapsed_action_seconds is not None]
        for index, visit in enumerate(timed):
            until = (
                timed[index + 1].elapsed_action_seconds if index + 1 < len(timed) else stop
            )
            if until is None or until < visit.elapsed_action_seconds:
                continue
            seconds[visit.room] = seconds.get(visit.room, 0.0) + (
                until - visit.elapsed_action_seconds
            )
        out.append(
            PlayerRoomPath(
                player_id=player.player_id,
                side=str(player.side),
                path=tuple(visits),
                death_room=death_room.get(player.player_id),
                seconds_in_room=dict(sorted(seconds.items(), key=lambda kv: -kv[1])),
            )
        )
    return tuple(out)
