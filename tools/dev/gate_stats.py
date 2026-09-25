"""Corpus stats before writing the S2 parity gate assertions (dev-time)."""
import sys, struct
sys.path.insert(0, 'src')
from pathlib import Path
from r6analytics.decoder.container import load
from r6analytics.decoder.scanner import load_patterns, scan_pattern
from r6analytics.config.loader import load_config
from r6analytics.ingest.reference_adapter import ReferenceParserAdapter

ROOT = Path(r'C:\Levi\r6 games kaosx')
pset = load_patterns()
adapter = ReferenceParserAdapter(load_config())

def str_field(win, fhash):
    j = win.find(b'\x22' + fhash)
    if j < 0:
        return None
    ln = win[j + 5]
    if ln == 0:
        return ''
    if ln > 64 or j + 6 + ln > len(win):
        return None
    raw = win[j + 6:j + 6 + ln]
    if not all(32 <= b < 127 for b in raw):
        return None
    return raw.decode()

def u32_field(win, fhash):
    j = win.find(b'\x22' + fhash)
    if j < 0 or win[j + 5] != 4:
        return None
    return struct.unpack_from('<I', win, j + 6)[0]

KILLER = bytes.fromhex('d9133cba')
TARGET = bytes.fromhex('ac190f70')
HSSHOT = bytes.fromhex('c198de70')

rows = []
for rec in sorted(ROOT.rglob('*.rec')):
    payload = load(rec).payload
    oracle = adapter.parse_round(rec).payload
    oplayers = oracle.get('players', [])
    okills = [f for f in oracle.get('matchFeedback', []) if f.get('type', {}).get('name') == 'Kill']
    oswaps = [f for f in oracle.get('matchFeedback', []) if f.get('type', {}).get('name') == 'OperatorSwap']
    # players
    pr_hits = scan_pattern(payload, pset.by_id('player_record'))
    ours = []
    for h in pr_hits:
        i = h.offset
        ln = payload[i + 5]
        name = payload[i + 6:i + 6 + ln]
        if 1 <= ln <= 64 and all(32 <= b < 127 for b in name):
            ours.append(name.decode())
    # feedback
    fb = scan_pattern(payload, pset.by_id('match_feedback'))
    named, nameless, types = [], 0, {}
    for h in fb:
        i = h.offset
        t = struct.unpack_from('<I', payload, i + 5)[0]
        types[t] = types.get(t, 0) + 1
        win = payload[i + 9:i + 9 + 512]
        k = str_field(win, KILLER)
        tg = str_field(win, TARGET)
        if k and tg:
            named.append((k, tg))
        else:
            nameless += 1
    opairs = {(k['username'], k['target']) for k in okills}
    npairs = set(named)
    rows.append({
        'file': rec.name[-11:],
        'opl': len(oplayers), ' ours': len(ours),
        'o_names_match': set(p.get('username') for p in oplayers) == set(ours),
        'okills': len(okills), 'named': len(named), 'npairs': len(npairs),
        'nameless': nameless, 'types': types,
        'pair_eq': opairs == npairs, 'o_missing': opairs - npairs, 'xtra': npairs - opairs,
        'oswaps': len(oswaps),
    })

for r in rows:
    print(r)
print()
print('TOTAL players match:', all(r['o_names_match'] for r in rows),
      '| pair_eq rounds:', sum(1 for r in rows if r['pair_eq']), '/', len(rows),
      '| swaps rounds:', sum(1 for r in rows if r['oswaps']))