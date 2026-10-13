"""Own decoder for the defended site label (stage S3).

VERIFIED on the 27-file corpus (docs/REPLAY_FORMAT.md section 11.3):

* The site is written as ``1a 90 F5 5E 89 [E] A4 31 6A 42 23 [E] AF 98 99 CA
  [len] [label]``, with ``<br/>`` between the two rooms
  (``2F Exhibition Room<br/>2F Office``).
* There are exactly **two** such records per round, one per team, in team order.
  Each holds the last site that team defended (empty before it ever defended).
  The round's site is the record at the index of the *defending* team
  (27/27 against the reference parser).
"""

from __future__ import annotations

from dataclasses import dataclass

from .framing import ENTITY_SIZE, TAG_ENTITY_FIELD, find_all

_SITE_CLASS = b"\x90\xf5\x5e\x89"
_SITE_TAIL_CLASS = b"\xa4\x31\x6a\x42"
_LABEL_FIELD = b"\xaf\x98\x99\xca"
_LINE_BREAK = "<br/>"


@dataclass(frozen=True)
class SiteRecord:
    offset: int
    entity_id: int
    raw_label: str

    @property
    def label(self) -> str:
        """Display form used by the rest of the engine: rooms joined by ``, ``."""
        return self.raw_label.replace(_LINE_BREAK, ", ")


def decode_site_records(payload: bytes) -> tuple[SiteRecord, ...]:
    """Every site record in payload order (two per round on the corpus)."""
    out: list[SiteRecord] = []
    for pos in find_all(payload, _SITE_CLASS):
        tag_at = pos - 1
        if tag_at < 0 or payload[tag_at] != 0x1A:
            continue
        entity_at = pos + 4
        tail_at = entity_at + ENTITY_SIZE
        write_at = tail_at + 4
        if payload[tail_at:write_at] != _SITE_TAIL_CLASS:
            continue
        if write_at >= len(payload) or payload[write_at] != TAG_ENTITY_FIELD:
            continue
        entity = payload[entity_at:tail_at]
        if payload[write_at + 1 : write_at + 1 + ENTITY_SIZE] != entity:
            continue
        field_at = write_at + 1 + ENTITY_SIZE
        if payload[field_at : field_at + 4] != _LABEL_FIELD:
            continue
        length = payload[field_at + 4]
        raw = payload[field_at + 5 : field_at + 5 + length]
        if len(raw) != length:
            continue
        out.append(
            SiteRecord(
                offset=tag_at,
                entity_id=int.from_bytes(entity, "little"),
                raw_label=raw.decode("utf-8", errors="replace"),
            )
        )
    return tuple(out)


def site_for_defending_team(records: tuple[SiteRecord, ...], defending_team: int | None) -> SiteRecord | None:
    """The record at the defending team's index, when the layout is the measured one."""
    if defending_team is None or len(records) != 2 or defending_team not in (0, 1):
        return None
    record = records[defending_team]
    return record if record.raw_label else None
