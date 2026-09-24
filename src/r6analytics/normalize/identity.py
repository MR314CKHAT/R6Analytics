"""Player identity consolidation across the rounds of a match.

Why this exists: the replay header carries a Ubisoft `profileID` GUID per player
(measured 270/270) but usernames and file-local ids can differ per round. Roster-based
analysis must key on something durable, so:

* primary key  = ``ubisoft:<profileID>``
* fallback key = ``filelocal:<numeric player id>``, flagged via quality
  (`Flag.INCOMPLETE_ROSTER` at round level, and recorded here as `profile_id is None`)

Display names are recorded for humans only and are never used as identifiers.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable, Sequence

from ..model.entities import PlayerIdentity, PlayerRound, RoundInfo, Side


@dataclass
class _Accumulator:
    player_id: str
    profile_id: str | None
    usernames: list[str] = field(default_factory=list)
    file_local_ids: list[str] = field(default_factory=list)
    sides: list[Side] = field(default_factory=list)
    rounds: int = 0

    def add(self, entry: PlayerRound) -> None:
        if entry.username and entry.username not in self.usernames:
            self.usernames.append(entry.username)
        self.rounds += 1
        if entry.side not in self.sides:
            self.sides.append(entry.side)

    def freeze(self) -> PlayerIdentity:
        return PlayerIdentity(
            player_id=self.player_id,
            profile_id=self.profile_id,
            usernames=tuple(self.usernames),
            file_local_ids=tuple(self.file_local_ids),
            rounds_played=self.rounds,
            sides=tuple(self.sides),
        )


def consolidate_players(rounds: Sequence[RoundInfo]) -> tuple[PlayerIdentity, ...]:
    """Merge per-round player entries into match-level player identities.

    Deterministic: players are ordered by first appearance across the (already
    round-ordered) input.
    """
    order: list[str] = []
    accumulators: dict[str, _Accumulator] = {}
    for round_info in rounds:
        for entry in round_info.players:
            acc = accumulators.get(entry.player_id)
            if acc is None:
                acc = _Accumulator(entry.player_id, entry.profile_id)
                accumulators[entry.player_id] = acc
                order.append(entry.player_id)
            if entry.profile_id and acc.profile_id is None:
                acc.profile_id = entry.profile_id
            acc.add(entry)
    return tuple(accumulators[pid].freeze() for pid in order)


def roster_signature(round_info: RoundInfo) -> tuple[str, ...]:
    """Sorted player ids of a round - useful to detect roster changes."""
    return tuple(sorted(p.player_id for p in round_info.players))


def players_missing_profile(rounds: Iterable[RoundInfo]) -> tuple[str, ...]:
    """Ids that had to fall back to a file-local key (flagged, not hidden)."""
    missing: list[str] = []
    for round_info in rounds:
        for entry in round_info.players:
            if entry.profile_id is None and entry.player_id not in missing:
                missing.append(entry.player_id)
    return tuple(missing)
