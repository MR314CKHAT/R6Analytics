# ROADMAP - staged plan

Stages are ordered so that every stage is independently verifiable against the
dev-time oracle before the next one starts. The oracle (pinned `r6-dissect`) is a
**test fixture only** and is never shipped; stages S3-S5 exist to make the
production analysis independent of it.

| Stage | Goal | Verifies | Status |
|---|---|---|---|
| S0 | Repo, config, docs, pinned oracle | setup reproducible (sha256) | done |
| S1 | Own container decoder | 27/27 bit-exact vs oracle | done |
| S2 | Own kill/death decoder | 199/199 kills, 27/27 pair_eq | done |
| S3 | Own roster + scoreboard decoder | players[]/stats[] parity 27/27 | open |
| S4 | Own defuser decoder + attribution fix | timing parity; attribution better than oracle | open |
| S5 | `ingest/own_adapter.py` replaces oracle | analysis output byte-identical vs oracle-fed run | open |
| S6 | Position decoding (FC-UPDATE) | unblocks the 7 blocked HB metrics | blocked (research) |
| S7 | Roles beyond hard_breacher | per-role evidence | blocked by S6 |

## Exit criteria per stage

- **S3**: `decoder/players.py` + `decoder/scoreboard.py` emit every field the
  normalize layer reads; oracle-parity test is 27/27 for usernames, operator id,
  team index and spawn. Unknown fields are `None`, never guessed.
- **S4**: `decoder/defuser.py` emits plant/disable *timing* (verified) and fixes
  attribution, which the oracle gets wrong (always `players[0]`).
- **S5**: `own_adapter` returns `RawRound(parser.kind="own")`; an end-to-end test
  runs `analyze_match` twice (oracle vs own) and diffs the two documents field by
  field, expecting equality on everything the own adapter covers.
- **S6**: a probe proves coordinate extraction; until then `derive/spatial.py`
  returns `available=False` and spatial metrics stay `unimplemented`.

## What is intentionally NOT on the roadmap

- A dashboard/UI before the analytics are validated against hand-labelled rounds.
- Any numeric value for a capability that is not `verified` or `derived`.
- FastAPI/DB/frontend scaffolding before the JSON document is the stable contract.

## Gates already passed (do not regress)

| Gate | Assertion | Test |
|---|---|---|
| container | 27/27 files bit-exact | `tests/test_container_oracle.py` |
| kills | 199/199, order + killer + target + headshot + clock | `tests/test_match_feedback.py` |
| normalize | identity/sides/outcome/phases | `tests/test_normalize.py` |
| derive | phases/trade seam | `tests/test_derive.py` |
| analysis e2e | document shape + pseudonymization | `tests/test_analysis_e2e.py` |
| validation | JSONL labels | `tests/test_validation.py` |