"""Per-player health summary of a round (damage taken, heals, downs, revives).

Input: the payload's ``healthEvents`` (own decoder, docs/REPLAY_FORMAT.md 11.8).
Each value is a sum over this player's own health component - the damage SOURCE
is not decoded, so nothing here says who dealt the damage.

Gated by capability ``damage_events``; empty without it.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ..ingest.base import CapabilitySet
from ..model.entities import RoundInfo


@dataclass(frozen=True)
class PlayerHealth:
    player_id: str
    side: str
    damage_taken: int
    hits_taken: int
    healed: int
    downs: int
    revives: int
    died: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "player_id": self.player_id,
            "side": self.side,
            "damage_taken": self.damage_taken,
            "hits_taken": self.hits_taken,
            "healed": self.healed,
            "downs": self.downs,
            "revives": self.revives,
            "died": self.died,
        }


def build_health_summaries(
    round_info: RoundInfo, capabilities: CapabilitySet
) -> tuple[PlayerHealth, ...]:
    if not capabilities.status("damage_events").allows_values:
        return ()
    events = round_info.raw_payload.get("healthEvents")
    if events is None:
        return ()
    totals: dict[str, dict[str, int]] = {}
    for event in events:
        name = str(event.get("username") or "")
        bucket = totals.setdefault(
            name, {"damage": 0, "hits": 0, "healed": 0, "downs": 0, "revives": 0, "dead": 0}
        )
        kind = event.get("kind")
        amount = int(event.get("amount") or 0)
        if kind == "damage":
            bucket["damage"] += amount
            bucket["hits"] += 1
        elif kind == "heal":
            bucket["healed"] += amount
        elif kind == "revive":
            bucket["revives"] += 1
        elif kind == "down":
            bucket["downs"] += 1
        elif kind == "dead":
            bucket["dead"] = 1
    out: list[PlayerHealth] = []
    for player in round_info.players:
        bucket = totals.get(player.username, {})
        out.append(
            PlayerHealth(
                player_id=player.player_id,
                side=str(player.side),
                damage_taken=bucket.get("damage", 0),
                hits_taken=bucket.get("hits", 0),
                healed=bucket.get("healed", 0),
                downs=bucket.get("downs", 0),
                revives=bucket.get("revives", 0),
                died=bool(bucket.get("dead", 0)),
            )
        )
    return tuple(out)
