# TODO

Status tracker. Every line states verified evidence, not intent. See
`docs/ROADMAP.md` for the staged plan and `docs/REPLAY_FORMAT.md` for the
byte-level evidence behind every "verified" claim.

Legend: **[done]** proven by a test/gate · **[wip]** in progress · **[open]** not started · **[blocked]** needs a capability we do not have

## Milestone 1 - vertical slice

| Item | Status | Evidence |
|---|---|---|
| Repo architecture + config layer | [done] | `config/*.toml`, `src/r6analytics/*` |
| Own `.rec` container decoder | [done] | 27/27 bit-exact vs oracle (`tests/test_container_oracle.py`) |
| Own kill/death decoder | [done] | 199/199 kills, 27/27 `pair_eq` (`tests/test_match_feedback.py`) |
| Normalized schema (players/rounds/state/events) | [done] | `normalize/*`, `model/*` |
| Map abstraction | [done] | `maps/registry.py` (sites/spawns/world ids; geometry intentionally open) |
| Role model + Hard Breacher | [done] | 10 roles declared, hard_breacher implemented, per-round provisional |
| Capability-gated metrics | [done] | 4 of 11 HB metrics compute; 7 honestly `unimplemented` |
| Facts vs derived vs interpretation separation | [done] | `model/facts.py`, separate JSON arrays |
| Validation seam (JSONL labels) | [done] | `validation/`, `tests/test_validation.py` |
| Machine-readable JSON output | [done] | `io/json_out.py`, `docs/examples/milestone1_output.json` |
| CLI | [done] | `r6a info|capabilities|analyze|rooms|schema|validate`, `--parser own|oracle` |
| Docs (spec/arch/data/roles/limits) | [done] | `docs/*.md` |
| **Own adapter replacing the oracle** | [done] | `ingest/own_adapter.py` is the default; 5/5 matches analyse identically to the oracle run on outcomes/kills/trades (`tests/test_own_adapter.py`) |
| Own roster decoder (players[]) | [done] | entity, profileID, numeric id, team, side, spawn 270/270; operator with swaps == header rolename 270/270 (`decoder/players.py`, `decoder/header.py`) |
| Own scoreboard decoder (stats[]) | [done] | deaths == kill feed 270/270, continuity across rounds; real score/assists (oracle: 0) (`decoder/scoreboard.py`) |
| Own defuser decoder (plant/defuse + attribution) | [done] | completions 8/8 identical; attribution 19/19 side+alive-consistent; attempts decoded (`decoder/defuser.py`) |
| Own site decoder | [done] | 27/27 identical (`decoder/site.py`) |
| Publishable path redaction | [done] | basename-only paths, no usernames/ids in prose (`tests/test_analysis_e2e.py::test_document_redacts_local_paths_by_default`) |
| Post-plant clock phase | [done] | 45 s defuser countdown, monotonic elapsed axis (`tests/test_timeline.py`) |
| Trades by the owner's rule | [done] | A killed by B, teammate C kills B within 5 s; room proximity reported (Y10S1: 15 trades, 11 same room); `require_same_room` switch (`derive/trade.py`) |
| `kill_trade` window validation | **[open]** | needs hand-labelled trades (JSONL seam exists); the 5 s window stays UNVALIDATED |
| Room-level player locations | [done] | 270/270 room paths, 199/199 kill rooms, 8/8 plant/disable in site rooms (`decoder/rooms.py`, `r6a rooms`, `tests/test_own_adapter.py`) |
| Coordinate decoding (FC-UPDATE) | [done] | positions per player: pawn bound by the operator id in its spawn record, 27/27 rounds complete, spawn clusters verified (`decoder/pawns.py`, REPLAY_FORMAT 14); clock ESTIMATED (`movement_clock`) |
| Health: damage taken, heals, DBNO, deaths without killer | [done] | health state "dead" == feed deaths 270/270 (Y10S1), 1463/1464 (Y11S3) (`decoder/health.py`, `tests/test_health_and_y11.py`) |
| Newer build Y11S3_Alpha04 | [done] | header, map ids, swaps, reconnects, killerless deaths (REPLAY_FORMAT 13); rooms unavailable on Y11S3 |
| Reinforcements per round (team) | [done] | pool starts at 10 in 27/27 + 36/36 rounds (`decoder/utility.py`) |
| Gadget usage per player | [wip] | counts decoded (partial): type not decoded, Solis/Iana/Amaru missed |
| Shots per player | [done] | magazine decreases on owned weapons, 27/27 rounds + Y11S3 (`decoder/weapons.py`, `decoder/ownership.py`) |
| Damage source (who hit whom) | [done as far as the data allows] | no attacker field (REPLAY_FORMAT 16); nearest-shot rule 85% on 957 fatal hits; ambiguous hits carry every candidate |
| Gadgets placed / removed per player | [done] | deployable arrays with owner, clock, room (`decoder/deployables.py`); removed = destroyed or picked up, destroyer unknown |
| Who reinforced which wall | [done as far as the data allows] | interaction-end rule (`decoder/interactions.py`, REPLAY_FORMAT 17): 76% probable, 20% ambiguous, 4% none on 42 rounds / 352 decrements, 143/143 probable agree with the in-hand signal; the wall itself stays unknown (position of the defender + room polygon instead) |
| Wall destruction (holes, rotations) | [wip] | who hit which panel where: 6993/7583 updates with player (`decoder/destruction.py`); hole events with ESTIMATED kind from hit counts and rooms on both sides (`derive/holes.py`); real geometry (polygon rule) open |
| Loadout names (weapons, gadgets) | [done] | from the spawn record + `config/game_items.toml` (external MIT table); ~97 % named except universal secondary gadgets |
| Rooms on the current build | [done, manual] | not in the file; the web app lets the user draw room polygons per map on a calibrated blueprint (Settings -> Rooms, `web/rooms.py`); protocol, viewer, positioning and events then name rooms; without polygons the protocol uses site distance + floor |
| Text protocol per round and player | [done] | `r6a protocol` (`io/protocol_report.py`): loadout, movement by zone/floor, shots, hits, kills with distance, gadgets, wall hits, defuser, DBNO; estimated/probable values marked |
| Primary corpus = the game's own replay folder | [done] | `paths.replay_root` is the Steam `MatchReplay` folder (rotating, spread sample of 30); the old Y10S1 corpus stays `legacy_replay_root` for oracle parity and room-label tests only |
| Movement clock | [wip] | estimated from anchors (median 1.5 s, p90 18 s); a packet-level tick was not found |
| Win condition | [done] | derived from events: defuse, elimination, bomb, time (`derive_win_condition`, `tests/test_win_condition.py`); header has no field |
| Y11S3 ids: Lair, Noor | [done] | Lair world id 417890697769 (sites/spawns measured), Noor operator id 456757346397 + spawn-record id 445003708757 (header rolename NOOR); Noor's loadout item ids still unnamed |
| **Local web app** | [done] | `python -m r6analytics.web`: SQLite store, background import, dashboard, matches, viewer, tactical map, heatmaps, players, teams, positions, events, review with notes, compare, reports, settings (`src/r6analytics/web/`, `tests/test_web.py`, `FEATURE_STATUS.md`); verified in the browser on 2 real Y11S3 matches |

## Beyond milestone 1

| Item | Status | Note |
|---|---|---|
| Remaining 9 roles | [blocked] | each needs positions/utility/damage it names |
| Team analysis (trading, spacing, executes) | [blocked] | needs positions |
| HTTP API + DB | [done] | stdlib `http.server` + `sqlite3` (`web/server.py`, `web/store.py`); the JSON document stays the contract (`/api/matches/{id}/analysis`) |
| Frontend / map canvas | [done] | no-build Preact+htm frontend with a metre-grid canvas (no map images: blueprints/calibration are still open) |

## Standing rules (do not regress)

1. Never emit a value for an `unimplemented` metric; carry `reason` + `missing_capabilities`.
2. Round outcome from score delta only (the round's own, else the match sequence); never from the `won` flag.
3. Facts / derived facts / interpretations stay in separate arrays.
4. Role assignments are per-round and provisional (operator prior only).
5. Every threshold lives in `config/default.toml` with a `why` comment.
6. Attribution is structural (entity links), never by byte distance; the header is the referee for operators.
