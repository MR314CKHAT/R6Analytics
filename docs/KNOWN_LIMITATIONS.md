# Known Limitations

Machine-readable form: `config/parser_capabilities.toml` (enforced in code).
This file explains each entry for humans. Corpus: 27 replays / 5 maps,
build Y10S1_Alpha02 (CodeVersion 9000883).

## Not decoded at all (`unavailable`)

| Instrument | Evidence it exists / why missing |
|---|---|
| `positions` | 119,886 FC-UPDATE packets per round are present but no coordinate extraction exists — separate research stage (spatial seam: `derive/spatial.py`) |
| `movement_rotation` | quaternion data not decoded |
| `utility_events` | no gadget deployment/reinforcement/breach-tool events exposed |
| `damage_events` | health/damage stream not decoded |
| `dbno_events` | DBNO state not decoded |
| `wall_destruction` | destruction events not decoded → a breach cannot be observed directly |
| `hit_events` | bullet hits/misses not decoded |
| `aim_direction` | aim/bone data not decoded |
| message-based feedback (free text, objective_located, battleye, player_leave, death_events, plant_start) | upstream skips all message feedback for CodeVersion ≥ Y9S1 (verified: none appear on our corpus) |

Consequences: everything breach-execution-related, spatial, economic
(droning/utility spend) and pressure-related is **UNIMPLEMENTED by design** —
the metrics exist with definitions and reasons, not with numbers.

## Present but limited

| Instrument | Status | Detail |
|---|---|---|
| `win_condition` | partial | present on the winning team in only 6/27 rounds |
| `team_won_flag` | unreliable | 4/27 rounds flag BOTH teams as won → never a verdict; outcomes come from score deltas |
| `defuser_attribution` | unreliable | credited username equals `players[0]` in 8/8 defuser events (upstream falls back to index 0) → events are emitted with `player_id = None` + `Flag.PLANT_ATTRIBUTION_UNRELIABLE` |

## Known data quirks handled visibly

* **Clock out-of-order tails**: 2 of 27 rounds have a late non-monotonic
  countdown → `Flag.CLOCK_OUT_OF_ORDER`, never silently re-sorted.
* **Phase ambiguity**: the preparation/action phase of a single clock value is
  not knowable in isolation; classification uses the sequence jump rule and can
  yield `unknown` → `Flag.CLOCK_UNKNOWN_PHASE`.
* **Hibana side conflict**: in one measured round Hibana sits on the team whose
  other operators contradict it — the operator is inconsistent, not the team.
  Hibana is marked `side = conflict` and excluded from side voting until
  reviewed (`config/operators.toml [side_conflicts]`).
* **Operator swaps**: 29 prep-phase swaps mean the roster operator is not
  always the played operator; `PlayerRound.effective_operator` applies the last
  observed swap.
* **Trade window UNVALIDATED**: default 8 s (r6-dissect hardcodes 3 s, a
  community tool uses 8 s). Configurable; always reported with the result.

## Method-level limitations

* Role assignments are `provisional` — operator prior only; no behaviour
  confirms a breach yet.
* `breach_to_plant_relationship` is correlation only (`causal_link_established:
  false`).
* Single-file analysis cannot reliably derive outcomes for rounds where the
  score delta is inconclusive (first observed round with 0-0 or ambiguous
  split) → `Flag.OUTCOME_UNRELIABLE`.
* All measurements come from ONE build (Y10S1_Alpha02). Version rules exist for
  ≥ Y9S1 message feedback, but other builds are untested.
