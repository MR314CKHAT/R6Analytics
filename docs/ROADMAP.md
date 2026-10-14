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
| S3 | Own roster + scoreboard decoder | players[]/stats[] parity 27/27 | **done** |
| S4 | Own defuser decoder + attribution fix | timing parity; attribution better than oracle | **done** |
| S5 | `ingest/own_adapter.py` replaces oracle | analysis output identical vs oracle-fed run | **done** |
| S6a | Room-level locations (HUD labels) | every player's room path; plant/disable rooms = site | **done** (REPLAY_FORMAT 11.7) |
| S6b | Coordinates (FC-UPDATE) | a probe proves coordinate extraction | wip: x/y/z of the 10 pawns found, pawn -> player and the movement clock missing (REPLAY_FORMAT 14) |
| S7 | Roles beyond hard_breacher | per-role evidence | blocked by S6 + utility decoding |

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

## Results S3-S5 (details: docs/REPLAY_FORMAT.md sections 11-12)

- **S3**: player entity, profile id, numeric id (= header join key), team, side,
  spawn, site, operator swaps and the in-game scoreboard decoded; 270/270 parity
  where the oracle is right, and the oracle shown wrong (with the header as
  referee) everywhere else.
- **S4**: plant/disable timing 8/8 identical; attribution structural (owner of
  the defuser-interaction entity), 19/19 side- and alive-consistent; attempts
  (start events) decoded.
- **S5**: `OwnDecoderAdapter` is the default parser of `analyze_match` and
  `r6a analyze`; the oracle is only used with `--parser oracle` and in tests.
  The end-to-end gate compares outcomes, kill events and trades of both runs
  (5/5 matches identical). The analysis output is not byte-identical by design:
  the own run carries fixes (attribution, swaps, start events) that the oracle
  run lacks.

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
| entity decoders | synthetic layouts (players, swaps, defuser, scoreboard, site, header) | `tests/test_entity_decoders.py` |
| own adapter | corpus soundness + oracle parity + own-vs-oracle analysis | `tests/test_own_adapter.py` |
| clock | prep/action/post-plant, monotonic elapsed | `tests/test_timeline.py` |