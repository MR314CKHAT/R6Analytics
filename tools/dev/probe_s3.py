import sys, struct
sys.path.insert(0, "src")
from pathlib import Path
from r6analytics.decoder.container import load
from r6analytics.decoder.scanner import load_patterns, scan_pattern
from r6analytics.config.loader import load_config
from r6analytics.ingest.reference_adapter import ReferenceParserAdapter

rec = sorted(next(d for d in Path(r"C:\Levi\r6 games kaosx").iterdir() if d.is_dir() and list(d.glob("*.rec"))).glob("*.rec"))[0]
c = load(rec)
payload = c.payload
oracle = ReferenceParserAdapter(load_config()).parse_round(rec).payload
pset = load_patterns()

print("=== HEADER PROPS (key -> value) ===")
for p in c.props:
    print(f"  {p.key!r} = {p.value!r}")
print("prop count:", len(c.props))

def field_walk(buf, start, maxf=44):
    out, pos = [], start
    for _ in range(maxf):
        if pos + 6 > len(buf) or buf[pos] != 0x22:
            break
        fh = buf[pos+1:pos+5].hex()
        ln = buf[pos+5]
        end = pos+6+ln
        if end > len(buf):
            break
        raw = buf[pos+6:end]
        e = {"h": fh, "len": ln}
        if ln == 4: e["u32"] = struct.unpack("<I", raw)[0]
        elif ln == 8: e["u64"] = struct.unpack("<Q", raw)[0]
        elif 1 <= ln <= 64 and all(32 <= b < 127 for b in raw): e["str"] = raw.decode()
        else: e["hex"] = raw.hex()[:40]
        out.append(e); pos = end
    return out

hits = scan_pattern(payload, pset.by_id("player_record"))
print("\n=== player_record hits:", len(hits), "===")
for i, h in enumerate(hits[:2]):
    print(f"--- record {i} offset={h.offset} ---")
    for f in field_walk(payload, h.offset):
        print("   ", f)

print("\n=== ORACLE players ===")
for p in oracle["players"]:
    print({"u": p.get("username"), "team": p.get("teamIndex"), "pid": p.get("profileID"), "id": p.get("id"), "spawn": p.get("spawn"), "op": p.get("operator")})