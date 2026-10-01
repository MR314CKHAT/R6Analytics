# TODO

Status tracker. Every line states verified evidence, not intent. See
`docs/ROADMAP.md` for the staged plan and `docs/REPLAY_FORMAT.md` for the
byte-level evidence behind every "verified" claim.

Legend: **[done]** proven by a test/gate · **[wip]** in progress · **[open]** not started · **[blocked]** needs a capability we do not have

## Milestone 1 - vertical slice (current target)

| Item | Status | Evidence |
|---|---|---|
| Repo architecture + config layer | [done] | `config/*.toml`, `src/r6analytics/*` |
| Own `.rec` container decoder | [done] | 27/27 bit-exact vs oracle (`tests/test_container_oracle.py`) |
| Own kill/death decoder | [done] | 199/199 kills, 27/27 `pair_eq` (`tests/test_match_feedback.py`) |
| Normalized schema (players/rounds/state/events) | [done] | `normalize/*`, `model/*` |
| Map abstraction | [done] | `maps/registry.py` (sites/spawns only; geometry intentionally open) |
| Role model + Hard Breacher | [done] | 10 roles declared, hard_breacher implemented, per-round provisional |
| Capability-gated metrics | [done] | 4 of 11 HB metrics compute; 7 honestly `unimplemented` |
| Facts vs derived vs interpretation separation | [done] | `model/facts.py`, separate JSON arrays |
| Validation seam (JSONL labels) | [done] | `validation/`, `tests/test_validation.py` |
| Machine-readable JSON output | [done] | `io/json_out.py`, `docs/examples/milestone1_output.json` |
| CLI | [done] | `r6a info|capabilities|analyze|schema|validate` |
| Docs (spec/arch/data/roles/limits) | [done] | `docs/*.md` |
| **Own adapter replacing the oracle** | **[open]** | analysis still uses `ingest/reference_adapter.py` (`kind: oracle`) |
| Own roster decoder (players[]) | **[wip]** | username 270/270 + initial operator 250/250 (`decoder/players.py`); profileID/spawn/nested table open |
| Own scoreboard decoder (stats[]) | **[open]** | `scoreboard_*` patterns measured, layout not mapped |
| Own defuser decoder (plant/defuse + attribution) | **[open]** | `defuser_timer` pattern measured; reference attribution unreliable |
| Publishable path redaction | **[wip]** | absolute `.rec` paths leak into default output |
| `kill_trade` window validation | **[open]** | 1 trade in 25 kills at 8 s -> needs calibration, not a guess |
| Position decoding (FC-UPDATE) | **[blocked]** | research spike; unlocks the 7 blocked HB metrics |

## Beyond milestone 1

| Item | Status | Note |
|---|---|---|
| Remaining 9 roles | [blocked] | each needs positions/utility/damage it names |
| Team analysis (trading, spacing, executes) | [blocked] | needs positions |
| FastAPI + DB | [open] | deliberately deferred; JSON document is the contract |
| Frontend / map canvas | [open] | deferred until analytics are validated |

## Standing rules (do not regress)

1. Never emit a value for an `unimplemented` metric; carry `reason` + `missing_capabilities`.
2. Round outcome from score delta only; the `won` flag is unreliable (4/27 double-flag).
3. Facts / derived facts / interpretations stay in separate arrays.
4. Role assignments are per-round and provisional (operator prior only).
5. Every threshold lives in `config/default.toml` with a `why` comment.