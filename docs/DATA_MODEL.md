# Data Model

Three epistemic categories — separate types, separate arrays, never merged
(implemented in `src/r6analytics/model/facts.py`):

| Category | Type | Question it answers | Required fields |
|---|---|---|---|
| Fact | `Fact` | "What was observed?" | `source` (SourceRef), `provenance`, `confidence`, `capability` |
| Derived fact | `DerivedFact` | "What follows by a named rule?" | `method` (RuleRef with thresholds), `inputs` (fact/event ids) |
| Interpretation | `Interpretation` | "What might it mean?" | `supporting`, `caveats`, `confidence`, `thresholds` |

## SourceRef — traceability anchor

`kind` ∈ `header_prop | payload_offset | parser_event | derived | config`, plus
`path`, `offset`, `prop`, `index` as applicable. Every event and fact resolves
back to a file + location. Event ids look like
`{match_id}:{Rnn}:{kind}#{seq:04d}`.

## Confidence vs Capability

* `Confidence` (observed/high/medium/low/unreliable/unavailable) — how much we
  trust THIS statement.
* `CapabilityStatus` (verified/derived/partial/unreliable/unavailable) — the
  health of the INSTRUMENT behind it. Only `verified`/`derived` may back a
  numeric metric (`CapabilityStatus.allows_values`).

A statement can be `confidence=high` on a `capability=verified` instrument while
another statement on the same round is `capability=unavailable` — that is the
whole point: absence stays visible per-instrument.

## Events

`model/events.py::EventKind` is the implemented vocabulary (round_start,
operator_selected, operator_swap, spawn_selected, kill, death,
defuser_plant_start, defuser_plant_complete, defuser_disable_start,
defuser_disable_complete, round_outcome). Defuser events carry the actor's
`player_id` only when capability `defuser_attribution` allows values.

`UNIMPLEMENTED_EVENT_KINDS` lists names that findings may REFER to with an
explicit reason (e.g. `breach_completed` → "needs wall destruction or gadget
events"). Emitting one of those kinds is a test failure
(`tests/test_analysis_e2e.py::test_unimplemented_event_kinds_are_absent`).

### Kill feed mapping (measured)

On this build `death_events` is unavailable (version rule ≥ Y9S1). Therefore:

* `kill` event: `player_id` = **killer**, `related_player_ids[0]` = **victim**.
* Deaths are read via `model/events.py::death_times()`, which also honours
  standalone `death` events if a future build emits them.

## Clock

`clock_seconds_remaining` is the **recorded countdown** (bigger = earlier in
real time within one phase). `phase` ∈ preparation/action/post_plant/unknown
comes from `normalize/timeline.py`: everything after a completed plant is
`post_plant` (45 s defuser countdown); before it the jump rule separates
preparation from action. `elapsed_action_seconds` is one monotonic axis over
action and post-plant time (`elapsed_is_lower_bound` when the plant completed
at `0:00`); derived trades use it.

## Rooms

Every round entry carries `rooms[]`: per player the observed `path` (room, phase,
clock, elapsed), the `death_room`, and `seconds_in_room` (action + post-plant).
Kill events add `killer_room` / `victim_room`, defuser events `room` — all only when
capability `room_locations` allows values (own decoder). Rooms are HUD labels, not
coordinates.

## Round outcome

`RoundOutcome.source` ∈ `score_delta | win_condition | unavailable`. Primary
source is the round's own score delta (`startingScore` → `score`, exactly one
team +1, measured 27/27); the match-level sequence is the fallback. The
payload's `won` flag never decides; an ambiguous flag only triggers
`Flag.TEAM_WON_FLAG_AMBIGUOUS` (oracle: 4/27 rounds).

## Player identity

Primary key `ubisoft:<profileID>` (measured 270/270); fallback
`filelocal:<id>` flagged via quality. Usernames are display-only, never keys.

## Quality flags

`model/quality.py::Flag` — code strings, not prose: `incomplete_roster`,
`operator_missing`, `team_index_missing`, `side_conflict`,
`clock_unknown_phase`, `clock_out_of_order`, `team_won_flag_ambiguous`,
`win_condition_missing`, `outcome_from_score_delta`, `outcome_unreliable`,
`plant_attribution_unreliable`, `partial_match`, `capability_missing`,
`unsupported_build`.
