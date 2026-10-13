# Known Limitations

Machine-readable form: `config/parser_capabilities.toml` (enforced in code).
This file explains each entry for humans. Corpus: 27 replays / 5 maps,
build Y10S1_Alpha02 (CodeVersion 9000883).

## Not decoded at all (`unavailable`)

| Instrument | Evidence it exists / why missing |
|---|---|
| `positions` | no **coordinates**: 119,886 FC-UPDATE packets per round are present but not decoded — research stage (spatial seam: `derive/spatial.py`). Room-level location IS available (`room_locations`, below) |
| `movement_rotation` | quaternion data not decoded |
| `utility_events` | gadget/breach EFFECTS are not decoded (what a gadget hit, whether a wall opened). Reinforcement counts and gadget-use counts ARE decoded, see below |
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
| `win_condition` | partial | only bomb outcomes are decoded (6/27 rounds); elimination/time wins carry no condition |
| `scoreboard kills` | — | the in-game scoreboard credits 2 of 199 kills to a different player than the kill feed; `kills` stays kill-feed based, the scoreboard value is reported separately |

Only with the dev-time oracle (`--parser oracle`, parser rule in
`config/parser_capabilities.toml`): `defuser_attribution` = unreliable (always
`players[0]`), `plant_start_events` = unavailable, `operator_swap` /
`scoreboard_stats` = partial, `team_won_flag` = unreliable. The production
decoder has none of these defects (docs/REPLAY_FORMAT.md section 12).

## Health (`damage_events`, `dbno_events`, `death_events` = verified)

* Damage is decoded on the **victim** side only (hp before/after). Who dealt it,
  and with which weapon or gadget, is not decoded.
* A player who reconnects mid-round (Y11S3) can die without a kill-feed entry
  (1/1464 deaths measured).

## Utility (`reinforcements` = verified, `gadget_usage` = partial)

* Reinforcements are counted per team (pool 10 → n); who reinforced is unknown.
* Gadget uses are count decreases on a player's gadget slots. The gadget type is
  not decoded, a few operators (Solis, Iana, Amaru) count elsewhere and are
  missed, and a picked-up gadget (count rising) is not a use. Because of that the
  capability is `partial`: shown in `r6a rooms` and the payload, kept out of
  metrics and the analysis document.
* Wall/hatch destruction is not decoded at all.

## Room locations (`room_locations` = verified, Y10S1 only)

* **Y11S3 does not record room changes any more**: the location entity is set once
  per round. Room paths are empty there; kill/plant rooms are `null`.

* A room is the game's HUD label, not a coordinate: no distance, line of sight or
  position inside a room. Two players in the same room can still be far apart.
* At room boundaries the label can flicker (`1F Gong Room > 1F Red Corridor >
  1F Gong Room` within one second); paths keep every change as recorded.
* After a death the body can still cross a boundary (14/199 deaths); paths are cut
  at the kill-feed death, so those samples never appear.
* The view location (drones, cameras, spectating) exists in the replay but is not
  decoded — a player's path is where their body is.
* `seconds_in_room` covers action + post-plant on the elapsed axis; when the plant
  completed at `0:00`, post-plant durations are lower bounds (see clock below).

## Known data quirks handled visibly

* **Post-plant clock**: after a completed plant the round clock restarts as a
  45 s defuser countdown. Events there are classified `post_plant`; their
  `elapsed_action_seconds` continues from the plant and is marked
  `elapsed_is_lower_bound` when the plant completed at `0:00` (time spent
  planting after the action clock expired is not recorded). The two formerly
  "out-of-order" rounds were exactly this.
* **Phase ambiguity**: a round whose only clocked events all fit the
  preparation clock (≤ 45 s) and show no phase jump cannot be placed →
  `unknown` + `Flag.CLOCK_UNKNOWN_PHASE`. Does not occur on the corpus.
* **Operator swaps**: 36 prep-phase swaps mean the roster operator is not
  always the played operator; `PlayerRound.effective_operator` applies the last
  observed swap. (The former "Hibana side conflict" was an oracle swap
  misattribution and is gone with the own decoder.)
* **Trade window UNVALIDATED**: default 8 s (r6-dissect hardcodes 3 s, a
  community tool uses 8 s). Configurable; always reported with the result.

## Method-level limitations

* Role assignments are `provisional` — operator prior only; no behaviour
  confirms a breach yet.
* `breach_to_plant_relationship` is correlation only (`causal_link_established:
  false`); it names the planter only when attribution is verified.
* Round outcomes come from the round's own header score delta, so single files
  work; only payloads without starting scores fall back to the match sequence
  and can end up `Flag.OUTCOME_UNRELIABLE`.
* All measurements come from ONE build (Y10S1_Alpha02). Version rules exist for
  ≥ Y9S1 message feedback, but other builds are untested.
