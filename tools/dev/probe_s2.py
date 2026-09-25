"""Probe: what is structurally around player_record / match_feedback pattern hits?

Dev-time exploration helper for stages S2-S4. Prints hex+ascii windows for the
first hits of each pattern of one replay, plus the oracle's view of the same
round (players, matchFeedback), so field boundaries become guessable.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

REPO = Path(r"c:\Users\leviathan\Desktop\AI B\Demo\R6Analytics")
sys.path.insert(0, str(REPO / "src"))

from r6analytics.decoder.container import load as load_rec  # noqa: E402
from r6analytics.decoder.scanner import load_patterns, scan_pattern  # noqa: E402
from r6analytics.config.loader import load_config  # noqa: E402
from r6analytics.ingest.reference_adapter import ReferenceParserAdapter  # noqa: E402

ROOT = Path(r"C:\Levi\r6 games kaosx")


def hexdump(data: bytes, base: int = 0) -> str:
    lines = []
    for off in range(0, len(data), 16):
        chunk = data[off : off + 16]
        hexs = " ".join(f"{b:02X}" for b in chunk)
        asc = "".join(chr(b) if 32 <= b < 127 else "." for b in chunk)
        lines.append(f"  {base + off:08X}  {hexs:<47}  {asc}")
    return "\n".join(lines)


def main() -> None:
    folder = next(d for d in ROOT.iterdir() if d.is_dir() and list(d.glob("*.rec")))
    rec = sorted(folder.glob("*.rec"))[0]
    print(f"file: {rec}")

    container = load_rec(rec)
    payload = container.payload
    print(f"payload: {len(payload):,} bytes")

    pset = load_patterns()
    for pid in ("player_record", "match_feedback", "time", "defuser_timer"):
        pat = pset.by_id(pid)
        hits = scan_pattern(payload, pat)
        print(f"\n=== {pid}: {len(hits)} hits ===")
        for hit in hits[:3]:
            window = payload[max(0, hit.offset - 32) : hit.offset + 96]
            print(f"--- hit at {hit.offset} (win -32..+96)")
            print(hexdump(window, hit.offset - 32))

    # strings near player_record hits: usernames are ascii in payload?
    cfg = load_config()
    adapter = ReferenceParserAdapter(cfg)
    raw = adapter.parse_round(rec)
    oracle = raw.payload
    print("\n=== oracle players ===")
    for p in oracle.get("players", []):
        print(" ", p.get("username"), p.get("profileID"), p.get("operator", {}).get("name"))
    print("\n=== oracle matchFeedback ===")
    for f in oracle.get("matchFeedback", [])[:8]:
        print(" ", json.dumps(f, ensure_ascii=False))

    # search usernames in payload
    print("\n=== username offsets in payload ===")
    for p in oracle.get("players", []):
        u = (p.get("username") or "").encode("utf-8")
        if not u:
            continue
        offs = []
        start = 0
        while True:
            i = payload.find(u, start)
            if i < 0:
                break
            offs.append(i)
            start = i + 1
            if len(offs) > 5:
                break
        print(f"  {p.get('username')!r}: {offs}")


if __name__ == "__main__":
    main()