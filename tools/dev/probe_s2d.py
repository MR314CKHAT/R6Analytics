"""Probe 4: walk player_record fields generically; find teamIndex + spawn fields.

Stage S2 research helper (dev-time only). Walks the `22 <hash4> <u8 len>
<bytes>` field frame from every player_record hit and prints the field table
for one attacker and one defender record, plus where spawn strings live.
"""

from __future__ import annotations

import struct
import sys
from pathlib import Path

REPO = Path(r"c:\Users\leviathan\Desktop\AI B\Demo\R6Analytics")
sys.path.insert(0, str(REPO / "src"))

from r6analytics.config.loader import load_config  # noqa: E402
from r6analytics.decoder.container import load as load_rec  # noqa: E402
from r6analytics.decoder.scanner import load_patterns, scan_pattern  # noqa: E402
from r6analytics.ingest.reference_adapter import ReferenceParserAdapter  # noqa: E402

ROOT = Path(r"C:\Levi\r6 games kaosx")
OP_FIELD = b"\x22\xa9\x26\x0b\xe4"


def walk_fields(payload: bytes, start: int, max_fields: int = 40) -> list[dict]:
    """Walk `22 <hash4> <u8 len> <bytes>` fields from a player_record hit."""
    fields = []
    pos = start
    for _ in range(max_fields):
        if pos + 6 > len(payload) or payload[pos] != 0x22:
            break
        fhash = payload[pos + 1 : pos + 5]
        ln = payload[pos + 5]
        end = pos + 6 + ln
        if end > len(payload):
            break
        raw = payload[pos + 6 : end]
        entry: dict = {"off": pos, "hash": fhash.hex(), "len": ln}
        if ln == 8:
            entry["u64"] = struct.unpack("<Q", raw)[0]
        elif 1 <= ln <= 64 and all(32 <= b < 127 for b in raw):
            entry["str"] = raw.decode()
        else:
            entry["hex"] = raw.hex()
        fields.append(entry)
        pos = end
        if pos + 1 <= len(payload) and payload[pos] != 0x22:
            break
    return fields


def main() -> None:
    folder = next(d for d in ROOT.iterdir() if d.is_dir() and list(d.glob("*.rec")))
    rec = sorted(folder.glob("*.rec"))[0]
    payload = load_rec(rec).payload
    oracle = ReferenceParserAdapter(load_config()).parse_round(rec).payload
    players = oracle.get("players", [])
    pset = load_patterns()
    pr_hits = [h.offset for h in scan_pattern(payload, pset.by_id("player_record"))]

    # locate one record per player, walk its fields, compare with oracle
    for p in players:
        u = (p.get("username") or "").encode()
        span = next((h for h in pr_hits if payload.find(u, h, h + 64) >= 0), None)
        if span is None:
            continue
        fields = walk_fields(payload, span)
        interesting = [
            f for f in fields
            if "str" in f or f.get("u64") or "A9260BE4" == f["hash"].upper().replace(" ", "")
        ]
        print(
            f"{p.get('username'):14} ti={p.get('teamIndex')} "
            f"spawn={p.get('spawn')!r} op_id={(p.get('operator') or {}).get('id')}"
        )
        for f in interesting:
            print(f"    {f}")

    # where do spawn/site strings occur?
    print("\n=== spawn string offsets ===")
    seen = set()
    for p in players:
        s = p.get("spawn")
        if not s or s in seen:
            continue
        seen.add(s)
        offs, start = [], 0
        needle = s.encode()
        while len(offs) < 5:
            i = payload.find(needle, start)
            if i < 0:
                break
            offs.append(i)
            start = i + 1
        print(f"  {s!r}: {offs}")

    # field hash frequency across all records -> candidate teamIndex hash
    from collections import Counter

    hashes = Counter()
    for h in pr_hits:
        for f in walk_fields(payload, h):
            hashes[f["hash"]] += 1
    print("\n=== field hash frequency over 10 records ===")
    for fh, n in hashes.most_common():
        print(f"  {fh}: {n}")


if __name__ == "__main__":
    main()
