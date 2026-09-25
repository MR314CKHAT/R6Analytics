"""Probe 3: operator/team fields, clock sequence, feedback types (dev-time only)."""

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


def find_all(payload: bytes, needle: bytes, limit: int = 40) -> list[int]:
    out, start = [], 0
    while len(out) < limit:
        i = payload.find(needle, start)
        if i < 0:
            break
        out.append(i)
        start = i + 1
    return out


def main() -> None:
    folder = next(d for d in ROOT.iterdir() if d.is_dir() and list(d.glob("*.rec")))
    rec = sorted(folder.glob("*.rec"))[0]
    payload = load_rec(rec).payload
    oracle = ReferenceParserAdapter(load_config()).parse_round(rec).payload
    players = oracle.get("players", [])
    pset = load_patterns()
    pr_hits = [h.offset for h in scan_pattern(payload, pset.by_id("player_record"))]

    print("=== operator.id as u64 LE vs player_record hits ===")
    for p in players:
        op = p.get("operator") or {}
        oid = op.get("id")
        if not oid:
            continue
        offs = find_all(payload, struct.pack("<Q", int(oid)))
        near = [o for o in offs if any(h - 512 < o < h + 4096 for h in pr_hits)]
        print(f"  {p.get('username'):14} {op.get('name'):8} offs={offs[:4]} near={near[:4]}")

    print("\n=== record offset per username ===")
    for p in players:
        u = (p.get("username") or "").encode()
        span = next((h for h in pr_hits if payload.find(u, h, h + 64) >= 0), None)
        ti = p.get("teamIndex")
        print(f"  {p.get('username'):14} teamIndex={ti} spawn={p.get('spawn')!r} record@{span}")

    print("\n=== time record sequence ===")
    seq = []
    for h in scan_pattern(payload, pset.by_id("time")):
        i = h.offset
        if i + 9 <= len(payload) and payload[i + 4] == 4:
            seq.append((i, struct.unpack_from("<I", payload, i + 5)[0]))
    print(f"  {len(seq)} records; first 12: {seq[:12]}")
    print(f"  last 8: {seq[-8:]}")
    vals = [v for _, v in seq]
    jumps = [(i, vals[i - 1], vals[i]) for i in range(1, len(vals)) if vals[i] > vals[i - 1] + 5]
    print(f"  upward jumps: {jumps}")
    if vals:
        print(f"  min={min(vals)} max={max(vals)}")

    print("\n=== match_feedback types ===")
    for h in scan_pattern(payload, pset.by_id("match_feedback")):
        i = h.offset
        typ = struct.unpack_from("<I", payload, i + 5)[0]
        window = payload[i : i + 200]
        texts = []
        for j in range(len(window) - 3):
            ln = window[j]
            if 8 <= ln <= 60 and j + 1 + ln <= len(window):
                cand = window[j + 1 : j + 1 + ln]
                if all(32 <= b < 127 for b in cand):
                    texts.append(cand.decode())
        print(f"  off={i} type_u32={typ} texts={texts[:3]}")


if __name__ == "__main__":
    main()
