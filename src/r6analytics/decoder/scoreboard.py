"""Own scoreboard decoder (stage S3).

VERIFIED on the 27-file corpus (docs/REPLAY_FORMAT.md section 11.5):

* Each player entity owns one scoreboard row entity, linked by
  ``1b [player] EB 21 9B 38 [row] 18 A5 91 A1``.
* Rows are updated with ``23 [row] [hash] 04 [i32]`` (+ ``22`` continuations).
* Values are **match-cumulative**: a row starts each round at the previous
  round's final value. Per-round values are therefore ``last - first``.

Field meaning was established against the kill feed:

=============  ==========  ==================================================
Hash           Meaning     Evidence
=============  ==========  ==================================================
``CD9C5D72``   deaths      per-round delta == kill-feed deaths (see tests)
``1CD2B19D``   kills       per-round delta == kill-feed kills except where the
                           game credits a kill differently from the feed
``4D737F9E``   assists     the reference parser reports 0 for all 270 entries
``ECDA4F80``   score       the reference parser reports 0 for all 270 entries
=============  ==========  ==================================================

Two further fields (``31A3D4D2``, ``8310F4F4``) are decoded but not named: their
meaning is not established, so they are exposed under their hash only.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .framing import FieldWrite, i32, iter_entity_chains, iter_links

_ROW_FIELD = b"\xeb\x21\x9b\x38"
_ROW_CLASS = b"\x18\xa5\x91\xa1"

FIELD_NAMES: dict[bytes, str] = {
    bytes.fromhex("1cd2b19d"): "kills",
    bytes.fromhex("cd9c5d72"): "deaths",
    bytes.fromhex("4d737f9e"): "assists",
    bytes.fromhex("ecda4f80"): "score",
    bytes.fromhex("31a3d4d2"): "field_31a3d4d2",
    bytes.fromhex("8310f4f4"): "field_8310f4f4",
}


@dataclass(frozen=True)
class ScoreboardRow:
    """One player's scoreboard row inside one round file."""

    owner_entity_id: int
    row_entity_id: int
    first: dict[str, int] = field(default_factory=dict)
    last: dict[str, int] = field(default_factory=dict)
    writes: int = 0

    def round_delta(self, name: str) -> int | None:
        """Value gained during this round (``last - first``), if observed."""
        if name not in self.last or name not in self.first:
            return None
        return self.last[name] - self.first[name]


def decode_scoreboard(payload: bytes) -> tuple[ScoreboardRow, ...]:
    """Scoreboard rows with first/last observed value per field, link order."""
    rows: dict[int, int] = {}
    for link in iter_links(payload, _ROW_FIELD, _ROW_CLASS):
        if link.child:
            rows.setdefault(link.child, link.parent)
    out: list[ScoreboardRow] = []
    for row_entity, owner in rows.items():
        first: dict[str, int] = {}
        last: dict[str, int] = {}
        count = 0
        writes: list[FieldWrite] = []
        for chain in iter_entity_chains(payload, row_entity):
            writes.extend(chain)
        writes.sort(key=lambda w: w.offset)
        for write in writes:
            name = FIELD_NAMES.get(write.field)
            if name is None or len(write.value) != 4:
                continue
            value = i32(write.value, 0)
            first.setdefault(name, value)
            last[name] = value
            count += 1
        out.append(ScoreboardRow(owner, row_entity, first, last, count))
    return tuple(out)
