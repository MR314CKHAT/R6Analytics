import sys, struct
sys.path.insert(0, 'src')
from pathlib import Path
from r6analytics.decoder.container import load
from r6analytics.decoder.scanner import load_patterns, scan_pattern
from r6analytics.config.loader import load_config
from r6analytics.ingest.reference_adapter import ReferenceParserAdapter
rec = sorted(next(d for d in Path(r'C:\Levi\r6 games kaosx').iterdir() if d.is_dir() and list(d.glob('*.rec'))).glob('*.rec'))[0]
payload = load(rec).payload
oracle = ReferenceParserAdapter(load_config()).parse_round(rec).payload
kills = [f for f in oracle['matchFeedback'] if f['type']['name'] == 'Kill']
pset = load_patterns()
fb = scan_pattern(payload, pset.by_id('match_feedback'))
times = [(h.offset, struct.unpack_from('<I', payload, h.offset + 5)[0])
         for h in scan_pattern(payload, pset.by_id('time')) if payload[h.offset + 4] == 4]

def field_walk(payload, start, maxf=30):
    out, pos = [], start
    for _ in range(maxf):
        if pos + 6 > len(payload) or payload[pos] != 0x22:
            break
        fh = payload[pos + 1:pos + 5].hex()
        ln = payload[pos + 5]
        end = pos + 6 + ln
        if end > len(payload):
            break
        raw = payload[pos + 6:end]
        e = {'h': fh, 'len': ln}
        if ln == 4:
            e['u32'] = struct.unpack('<I', raw)[0]
        elif ln == 8:
            e['u64'] = struct.unpack('<Q', raw)[0]
        elif 1 <= ln <= 64 and all(32 <= b < 127 for b in raw):
            e['str'] = raw.decode()
        else:
            e['hex'] = raw.hex()
        out.append(e)
        pos = end
    return out

print('kill | headshot | c198de70 | preceding tick | oracle_t')
for k in kills:
    name = k['username'].encode()
    tgt = k['target'].encode()
    hit = None
    for h in fb:
        w = payload[h.offset:h.offset + 160]
        if name in w and tgt in w and w.find(name) < w.find(tgt):
            hit = h.offset
            break
    if hit is None:
        print(k['username'], 'NOT FOUND')
        continue
    fields = field_walk(payload, hit + 9)
    hs = next((f.get('u32') for f in fields if f['h'] == 'c198de70'), None)
    before = [t for t in times if t[0] <= hit]
    tick = before[-1] if before else None
    print(f"{k['username']:12} -> {k['target']:16} hs={k['headshot']!s:5} c198={hs} tick={tick} oracle_t={k['timeInSeconds']}")