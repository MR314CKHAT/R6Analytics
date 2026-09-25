"""Probe 6: raw hex of one kill feedback record + one nameless record."""
from __future__ import annotations
import sys
from pathlib import Path
REPO = Path(r"c:\Users\leviathan\Desktop\AI B\Demo\R6Analytics")
sys.path.insert(0, str(REPO / "src"))
from r6analytics.decoder.container import load
from r6analytics.decoder.scanner import load_patterns, scan_pattern
ROOT = Path(r"C:\Levi\r6 games kaosx")

def dump(payload, base, length):
    win = payload[base:base + length]
    for off in range(0, len(win), 16):
        c = win[off:off + 16]
        hexs = " ".join(f"{b:02X}" for b in c)
        asc = "".join(chr(b) if 32 <= b < 127 else "." for b in c)
        print(f"{base + off:08X}  {hexs:<47}  {asc}")

def main():
    folder = sorted(d for d in ROOT.iterdir() if d.is_dir() and list(d.glob("*.rec")))[0]
    rec = sorted(folder.glob("*.rec"))[0]
    payload = load(rec).payload
    pset = load_patterns()
    hits = scan_pattern(payload, pset.by_id("match_feedback"))
    for h in hits:
        i = h.offset
        win = payload[i:i + 140]
        if b"ive.l" in win and b"Mr.GucciCoochie" in win:
            print(f"=== kill record @ {i}")
            dump(payload, i, 140)
            break
    for h in hits:
        i = h.offset
        if i < 100000 and payload[i + 5] == 0:
            print(f"\n=== nameless type0 @ {i}")
            dump(payload, i, 96)
            break
    for h in hits:
        i = h.offset
        if payload[i + 5] == 1:
            print(f"\n=== type1 @ {i}")
            dump(payload, i, 96)
            break

if __name__ == "__main__":
    main()