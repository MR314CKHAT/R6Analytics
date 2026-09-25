"""Probe 2: map player_record fields to oracle values; find GUID bytes + operators.

Stage S2 research helper (dev-time only). For each oracle player we search the
payload for the profileID bytes (raw + Microsoft GUID order), print field
windows around each player_record hit, and search operator names as strings.
"""

from __future__ import annotations

import struct
import sys
from pathlib import Path

REPO = Path(r"c:\Users\leviathan\Desktop\AI B\Demo\R6Analytics")
sys.path.insert(0, str(REPO / "src"))

from r6analytics.decoder.container import load as load_rec  # noqa: E402
from r6analytics.decoder.scanner import load_patterns, scan_pattern  # noqa: E402
from r6analytics.config.loader import load_config  # noqa: E402
from r6analytics.ingest.reference_adapter import ReferenceParserAdapter  # noqa: E402

ROOT = Path(r"C:\Levi\r6 games kaosx")


def guid_variants(guid: str) -> dict[str, bytes]:
    h = guid.replace("-", "")
    raw = bytes.fromhex(h)
    d1, d2, d3 = struct.unpack("<IHH", raw[:8])
    ms = struct.pack(">IHH", d1, d2, d3) + raw[8:]
    le = struct.pack("<IHH", d1, d2, d3) + raw[8:]
    return {"raw_hex": raw, "ms_guid": ms, "le_guid": le}


def find_all(payload: bytes, needle: bytes, limit: int = 10) -> list[int]:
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

    cfg = load_config()
    oracle = ReferenceParserAdapter(cfg).parse_round(rec).payload
    players = oracle.get("players", [])

    print("=== profileID byte search ===")
    for p in players[:4]:
        pid = p.get("profileID", "")
        for name, variant in guid_variants(pid).items():
            offs = find_all(payload, variant)
            print(f"  {p.get('username')!r} {name}: {offs[:5]}")

    print("\n=== operator name strings in payload ===")
    for p in players:
        op = (p.get("operator") or {}).get("name", "")
        offs = find_all(payload, op.encode("utf-8"))
        print(f"  {op!r}: {offs[:6]}")

    print("\n=== username strings in payload ===")
    for p in players[:5]:
        u = (p.get("username") or "").encode("utf-8")
        print(f"  {p.get('username')!r}: {find_all(payload, u)[:6]}")

    pset = load_patterns()
    hits = scan_pattern(payload, pset.by_id("player_record"))
    print("\n=== player_record field windows (200 bytes) ===")
    for h in hits[:2]:
        win = payload[h.offset : h.offset + 200]
        print(f"--- hit {h.offset}")
        for off in range(0, len(win), 16):
            chunk = win[off : off + 16]
            hexs = " ".join(f"{b:02X}" for b in chunk)
            asc = "".join(chr(b) if 32 <= b < 127 else "." for b in chunk)
            print(f"  {h.offset + off:08X}  {hexs:<47}  {asc}")

    print("\n=== time record values (first 15) ===")
    times = scan_pattern(payload, pset.by_id("time"))
    vals = []
    for h in times[:15]:
        if payload[h.offset + 5] == 4:
            v = struct.unpack_from("<I", payload, h.offset + 6)[0]
            vals.append((h.offset, v))
    print(" ", vals)

    print("\n=== oracle matchFeedback ===")
    for f in oracle.get("matchFeedback", []):
        print(" ", f)


if __name__ == "__main__":
    main()
