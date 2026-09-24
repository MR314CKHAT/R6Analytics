# R6Analytics

Competitive replay analytics engine for **Rainbow Six Siege** `.rec` files.
Unofficial project — not affiliated with or endorsed by Ubisoft.

## What this is

A pipeline that turns local `.rec` replays into an auditable JSON analysis:

```
.rec -> decoder/ (own container reader) -> ingest/ (RawRound boundary)
     -> normalize/ (rounds, identity, clock phases, primitive events)
     -> derive/    (phase spans, kill trades, spatial seam)
     -> roles/     (per-round role assignment, evidence + confidence)
     -> metrics/   (capability-gated: UNIMPLEMENTED instead of invented numbers)
     -> analysis/  -> io/json_out.py -> document
```

The core rule, enforced in code: **a metric whose underlying observable is not
`verified`/`derived` returns `UNIMPLEMENTED` with a reason — never a number.**

## Quick start

```powershell
# Python >= 3.14 required (stdlib compression.zstd, PEP 784)
python -m venv .venv
.\.venv\Scripts\python -m pip install -e .[dev]

# optional, DEV ONLY: pinned third-party parser as a comparison oracle
.\.venv\Scripts\python scripts\setup_parser.py

.\.venv\Scripts\python -m pytest            # unit tests (no corpus needed for most)
.\.venv\Scripts\python -m r6analytics.cli info
.\.venv\Scripts\python -m r6analytics.cli capabilities
.\.venv\Scripts\python -m r6analytics.cli analyze <folder-with-.rec> --out out\result.json
.\.venv\Scripts\python -m r6analytics.cli schema
.\.venv\Scripts\python -m r6analytics.cli validate <result.json> <labels.jsonl>
```

The replay corpus lives OUTSIDE the repository (default `C:/Levi/r6 games kaosx`,
override with `R6A_REPLAY_ROOT`). `.rec` files are never committed.

## Documentation

| Document | Contents |
|---|---|
| [docs/PROJECT_SPEC.md](docs/PROJECT_SPEC.md) | goals, non-goals, milestone definition |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | layering rules and dependency direction |
| [docs/REPLAY_FORMAT.md](docs/REPLAY_FORMAT.md) | measured format facts + evidence log |
| [docs/DATA_MODEL.md](docs/DATA_MODEL.md) | facts vs derived vs interpretations |
| [docs/ROLE_MODEL.md](docs/ROLE_MODEL.md) | the ten roles and what implements them |
| [docs/KNOWN_LIMITATIONS.md](docs/KNOWN_LIMITATIONS.md) | what is UNIMPLEMENTED and why |
| [docs/PUBLISHING.md](docs/PUBLISHING.md) | licensing, oracle exclusion, privacy |
| [docs/THIRD_PARTY_NOTICES.md](docs/THIRD_PARTY_NOTICES.md) | third-party components |
| [docs/examples/milestone1_output.json](docs/examples/milestone1_output.json) | real example output |

## Status (milestone 1)

* Own `.rec` container decoder: bit-exact vs reference on 27/27 corpus replays.
* Full analysis pipeline producing validated JSON with embedded provenance.
* Hard Breacher role wired end-to-end; the other nine roles are **declared** with
  explicit reasons for not being implemented.
* 11 of 11 hard-breacher metrics exist; 4 compute values, 7 are blocked by
  missing capabilities and say so.
* Positions/utility/destruction decoding: **not started** (separate research
  stage; see `derive/spatial.py`).
