# Known Limitations

Machine-readable form: `config/parser_capabilities.toml` (enforced in code).
This file explains each entry for humans. Corpus: 27 replays / 5 maps,
build Y10S1_Alpha02 (CodeVersion 9000883).

## Not decoded at all (`unavailable`)

| Instrument | Evidence it exists / why missing |
|---|---|
| `hit_events` | bullet hits/misses not decoded; shots ARE (`shot_events`), hits on players only through `damage_attribution` |
| `movement_rotation` | quaternion data not decoded |
| `utility_events` | gadget/breach EFFECTS are not decoded (what a gadget hit, whether a wall opened). Reinforcement counts and gadget-use counts ARE decoded, see below |
| `reinforcement_attribution` | the wall is not referenced anywhere; the reinforcer IS attributed (partial, see below and REPLAY_FORMAT 17) |
| `aim_direction` | aim/bone data not decoded |
| `camera_drone_possession` | who is in cams or in a drone is not written as a reference anywhere (REPLAY_FORMAT 17.1); drones only carry deployed/gone states |
| message-based feedback (free text, objective_located, battleye, player_leave, death_events, plant_start) | upstream skips all message feedback for CodeVersion ≥ Y9S1 (verified: none appear on our corpus) |

Consequences: everything breach-execution-related, spatial, economic
(droning/utility spend) and pressure-related is **UNIMPLEMENTED by design** —
the metrics exist with definitions and reasons, not with numbers.

## Present but limited

| Instrument | Status | Detail |
|---|---|---|
| `positions` | partial | world x/y/z per player from the movement section, bound to the player by the operator id in the pawn's spawn record (27/27 rounds complete). Partial only because the TIME of a sample is estimated (`movement_clock`): median 1.5 s, 90th percentile 18 s off at the death anchors. In the payload (`playerPositions`), not in metrics |
| `movement_clock` | partial | interpolation by payload offset between anchors (prep start, attacker spawn, deaths, round end); never a tick |
| `wall_destruction` | partial | who hit which panel where (92 % of 7 583 updates carry the player); the hole geometry is not decoded. `derive/holes.py` groups hits (2 m, 5 s) into hole events and ESTIMATES the kind from the hit count (20+ hits = large / walkable, 8-19 = medium, less = small); with room polygons the hole is named by the rooms on both sides of the wall. Time estimated |
| `loadout_items` | partial | weapon/gadget names from the spawn record via `config/game_items.toml` (external MIT table): primaries/secondaries/operator gadgets ~97 % named, universal secondary gadgets ~40 % |
| `room_locations` on the current build | partial | the file carries no room labels; the web app lets the user draw room polygons per map (Settings -> Rooms) and labels every position with them (`web/rooms.py`). Accuracy = accuracy of the polygons and of the estimated path; nothing is inferred automatically |
| `reinforcement_attribution` (2026-10-15) | partial | the pool is a team counter without a player or wall. `decoder/interactions.py`: the reinforcer's interaction component is reset (`66AC7724 = 0` chain) 200-1400 bytes after the pool write; the defender with the nearest reset within 2000 bytes is `probable` (76 % of 352 decrements on 42 rounds), a second defender's reset in the window makes it `ambiguous` (20 %, nearest picked, listed with the other candidate, NOT counted in player totals), 4 % have none. Checked against the independent signal "reinforcement slot leaves the hand": 143/143 of the probable ones agree, 25/33 of the ambiguous ones. No oracle names the reinforcer; the wall stays unknown (the defender's position on the estimated clock + room polygon instead). Earlier rules (packet gap in the position stream, interaction STATE, score deltas, slot in hand) are superseded or rejected |
| `damage_attribution` (measured 2026-10-15) | partial | 957 fatal hits on 143 Y11S3 rounds: nearest enemy shot = killer in 85% (95% with one shooter in the window, 72% with several, 5% no shot in the window). Position-, weapon-damage-, shot-count- and order-based alternatives did not beat it beyond noise (docs/WEBAPP.md); the attacker stays `probable`/`ambiguous`, never a fact |
| `win_condition` | partial | DERIVED, not read: `DisabledDefuser` (defuse completed), `KilledOpponents` (every opponent in the kill feed), `DefusedBomb` (plant never disabled), `Time` (defence, no plant, action clock at 0:00); anything else stays absent. The header has no win-condition field (`ingest/own_adapter.derive_win_condition`) |
| `scoreboard kills` | — | the in-game scoreboard credits 2 of 199 kills to a different player than the kill feed; `kills` stays kill-feed based, the scoreboard value is reported separately |

Only with the dev-time oracle (`--parser oracle`, parser rule in
`config/parser_capabilities.toml`): `defuser_attribution` = unreliable (always
`players[0]`), `plant_start_events` = unavailable, `operator_swap` /
`scoreboard_stats` = partial, `team_won_flag` = unreliable. The production
decoder has none of these defects (docs/REPLAY_FORMAT.md section 12).

## Health (`damage_events`, `dbno_events`, `death_events` = verified)

* Damage is decoded on the **victim** side only (hp before/after). The attacker
  is **not in the data**; `damage_attribution` = partial names the enemy whose
  shot is nearest to the hit (within 3000 payload bytes either way). Validated
  on fatal hits against the kill feed: current build 55/58 attributed ones
  correct, Y10S1 66/69; about half of all hits get an attacker at all (melee,
  gadgets, explosions, fire stay open). Two enemies shooting at once →
  `ambiguous`. Shown in the payload, `r6a protocol` and `r6a rooms`, never in
  metrics.
* Shots (`shot_events` = verified) are decreases of a weapon's total ammo; a
  burst can fold into one write (`rounds` keeps the size). Reloads are not
  shots. The weapon name comes from the spawn record (`loadout_items`).
* A player who reconnects mid-round (Y11S3) can die without a kill-feed entry
  (1/1464 deaths measured).

## Utility (`reinforcements` = verified, `gadget_usage` = partial)

* Reinforcements are counted per team (pool 10 → n); the reinforcer is attributed by the interaction end after the pool drop (`probable` / `ambiguous`, above), the wall is not.
* Gadget uses are count decreases on a player's gadget slots. The gadget type is
  not decoded, a few operators (Solis, Iana, Amaru) count elsewhere and are
  missed, and a picked-up gadget (count rising) is not a use. Because of that the
  capability is `partial`: shown in `r6a rooms` and the payload, kept out of
  metrics and the analysis document.
* Deployables (`gadget_placement` = verified, `gadget_destruction` = partial):
  gadgets and drones per player with place / remove clock and room. `removed`
  is destroyed OR picked up (the data does not say which, nor by whom); a drone
  is two entities, so it can appear twice; the gadget type is not decoded.
* Wall/hatch destruction: found in the movement section, not decoded (above).

## Room locations (`room_locations` = verified, Y10S1 only)

* **The current build (Y11S3) does not record room names**: the location entity
  is set once per round, the HUD label is computed on the client from map
  volumes that are not in the file. Room paths are empty there; kill/plant rooms
  are `null`. The protocol reports positions as distance to the site centre
  (mean of the defenders' first positions) and floor level instead. Real room
  names on the current build need map geometry (room polygons per map) from
  outside the replay.
* On Y11S3 the spawn record's position field is a placeholder near the origin;
  `spawnPosition` therefore uses the pawn's first position packet (both builds).
* Skopós' two bodies emit no `B8 03` position packets: no track for that player.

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

## Attacker field: searched, not found (2026-10-15)

Two byte probes on 144 and 190 fatal hits (`scratchpad` scripts, documented in
docs/REPLAY_FORMAT.md 16): within ±1200/±1500 bytes of the victim's health
decrease neither the killer's player entity id (10 random occurrences, max 1 per
relative offset) nor any entity owned by the killer (weapons, gadgets; no relative
offset with more than 4 killer vs 2 other occurrences) appears. The health update
carries no attacker reference; damage attribution stays the shot-proximity
heuristic.
