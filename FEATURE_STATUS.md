# FEATURE_STATUS - local web app (`python -m r6analytics.web`)

Status values: **implemented+tested** (automated test or checked in the browser with
real Y11S3 replays, 2 matches / 18 rounds, 14 Oct 2026) · **implemented, not fully
tested** · **partial** · **not implemented** · **impossible (data missing)**.
"Checked in the browser" means the page was opened against the imported matches
and its numbers were compared with the API/protocol output; it is not a unit test.

## Replay data available to every page (own decoder, current build Y11S3)

| Data | Status | Note |
|---|---|---|
| Rounds, map, site, teams, scores, round end | implemented+tested | header + payload; winner from the score delta |
| Win condition | partial | DERIVED from events (defuse, elimination, bomb, time); `None` when none applies |
| Kills, headshots, killer-less deaths, DBNO, revives, health | implemented+tested | kill feed + health component |
| Damage dealt per player | partial | "probable" attribution (nearest enemy shot): 85% of 957 fatal hits match the kill feed (95% with one shooter, 72% with several); alternatives measured and rejected, no attacker field in the file (REPLAY_FORMAT 16); ambiguous hits list every candidate shooter |
| Shots per player | implemented+tested | total-ammo decreases |
| Wall hits (holes) per player, large vs small | implemented+tested | destruction updates; position = panel, time estimated |
| Hole events with estimated kind (small / medium / large-walkable) and the rooms on both sides | implemented+tested | `derive/holes.py`, `tests/test_holes_and_reinforcements.py`; kind = hit-count estimate, not geometry |
| Who placed a reinforcement (interaction end after the pool drop) | implemented+tested | `decoder/interactions.py`, `tests/test_interactions.py`; 76% probable, 20% ambiguous (candidates listed, not counted), 4% none on 352 decrements; 143/143 probable ones agree with the independent in-hand signal; the wall itself is not in the data; needs re-decoded rounds |
| Gadgets/drones placed and removed, per player | partial | counts + item name from the loadout; destroyed-by-whom not decoded |
| Reinforcements | partial | team counter plus the probable reinforcer (interaction end); which wall is not in the data |
| Operator, spawn, loadout (weapons, gadgets) | implemented+tested | spawn records; unknown new items stay `null` |
| Player positions (x/y/z) | implemented+tested | pawn spawn records, ~1 sample/s; 1 pawn per round may stay unmapped |
| Movement clock | partial | ESTIMATED (anchors: spawns, deaths, round end; median 1.5 s, p90 18 s); flagged `~` |
| Room names | partial | not in the file; user-drawn room polygons per map (Settings -> Rooms, `web/rooms.py`) label positions in protocol, viewer, positioning and events; without polygons: distance to site + floor band |
| Map images / blueprints | impossible (data missing) | no map geometry in the project; 10 m grid in world metres |
| Aim direction, line of sight, sound | impossible (data missing) | not decoded |

## Pages

| Feature | Status | Note |
|---|---|---|
| Dashboard (counts, recent matches, event types, imports, top players, quality) | implemented+tested | |
| Matches list, search, map/playlist/tag filters, delete, re-analyse | implemented+tested | search covers map, folder, match id, player |
| Match tags (ranked/scrim/official/custom/casual/other) and statistics scope | implemented+tested | tag from the playlist at import, editable per match; scope applies to Players, dashboard, players CSV (`tests/test_web.py`) |
| Tracked players (team roster) | implemented+tested | Players page hides randoms by default; totals unchanged |
| Player statistics table (K/D/A, +/−, K/R, HS%, KOST, survival, entry kills/deaths, traded deaths, plants, defuses, damage, shots, wall hits, paths, operators) + CSV | implemented+tested | derived in `player_totals`; definitions on the page |
| Round Review scoreboard (K/D/A, HS, damage, score, shots, walls, gadgets, alive) | implemented+tested | assists and score from the in-game scoreboard |
| Map images (blueprints) with calibration and preview | implemented, not fully tested | user-supplied images in `config/map_images`; calibration by edge coordinates and absolute z range; no images shipped (copyright) |
| Room polygon editor (click vertices, z range, export/import JSON, publish to config/rooms, coverage check) and room names everywhere | implemented, not fully tested | `tests/test_rooms.py`, `tests/test_web.py`; rooms from `config/rooms/*.json` ship with the project, the database adds/overrides |
| English UI and text protocol | implemented+tested | protocol tests updated |
| Import: folder browser under allowed roots, multi-select, dedupe (path+size+mtime), progress, cancel, errors per file | implemented+tested | background thread; 409 while running |
| Import of folders outside the allowed roots | implemented+tested | refused (403), roots configurable under Einstellungen |
| Match detail: rounds table, scoreboard per round, flow charts, streaks | implemented+tested | |
| Match detail: analysis document (findings, derived facts, roles, metrics, quality) | implemented, not fully tested | rendered from `to_document`; findings depend on implemented metrics |
| Match detail: full text protocol, notes, data-quality tab, exports | implemented+tested | |
| Replay Viewer: tracks, time slider, play/pause 0.5-8x, step ±5 s, event stepping (n/b), keyboard | implemented+tested | positions follow the ESTIMATED clock |
| Replay Viewer: event overlay (kills, deaths, plants, gadgets, wall hits, damage, shots), filters, player highlight/hide, floor filter, HP/state per player | implemented+tested | |
| Replay Viewer: markers (saved as notes), screenshot PNG, fullscreen, zoom/pan | implemented, not fully tested | fullscreen depends on the browser API |
| Tactical Map: many rounds of one map, side/player/time-window/floor filters, kills/plants overlay, spawns, screenshot | implemented+tested | floors are 3 m bands relative to each round's site level |
| Heatmaps: samples / dwell seconds / events, cell size, filters, explanation of each mode | implemented+tested | event positions = path position at event time |
| Event Timeline: global table, filters (match, round, map, types, actor), pagination, CSV of a page, click -> viewer | implemented+tested | |
| Player profile: totals with denominators, per side/operator/map, spawns, loadouts, first-kill/death timing, rounds list | implemented+tested | damage = probable |
| Team Analytics: side results, win conditions, plants, first kill, operators, spawns, time to site, roamers, spread chart, per-round table, transparent statements | implemented, not fully tested | derived in the browser from estimated paths |
| Positionsanalyse: who-was-where at a time, distance-to-site chart, team spread chart, zone dwell table | implemented+tested | zones as in the protocol (< 8 / 18 / 35 m) |
| Rundenanalyse: protocol with search/player filter, notes with category/time/segment/player, edit/delete, key events -> note time, exports | implemented+tested | notes persist in SQLite |
| Vergleich: players, rounds (synced timeline, two maps), matches, attack vs defence per site | implemented, not fully tested | |
| Reports: match report/protocol/CSV/JSON, per round, players CSV, preview + clipboard | implemented+tested | text only, no PDF |
| Einstellungen: roots, database, capabilities of the build, import log, shortcuts, security notes, reset local view state | implemented+tested | |
| Keyboard shortcuts | implemented+tested | Space, arrows, Home/End, n/b, f |
| Dark mode | implemented+tested | only theme |
| Persistence (SQLite, WAL, schema version, migrations) | implemented+tested | schema v2; forward migrations in `Store._migrate` (v1 → v2 adds match tags) |
| Performance: background import, cached round payloads (gzip), pagination, position limits | implemented, not fully tested | 18 rounds: 14k samples, 12k events; viewer loads one round (~1-2 MB JSON) |
| Security: 127.0.0.1 only, no uploads, path validation, body limit, no shell | implemented+tested | `tests/test_web.py` covers 403/404 cases |

## Not implemented

| Feature | Why |
|---|---|
| Automatic room polygons from blueprints | the polygons are drawn by hand (once per map); extracting them from images automatically is not attempted |
| Room names on the current build | not recorded by the game (Y10S1 had HUD labels; see `docs/KNOWN_LIMITATIONS.md`) |
| Who reinforced which wall, who destroyed a gadget | not in the data (team counter / state changes without an actor) |
| Exact damage source | only probable attribution; melee, explosions, gadgets stay open |
| Video/clip export, PDF reports | out of scope (text/CSV/JSON/PNG only) |
| Multi-user / remote access | deliberately local (no auth) |

## Verified on 14 Oct 2026 (real replays)

* Import of 2 ranked matches (Lair, Bank; 18 rounds) through the browser: 0 errors.
* Dashboard, Matches, Match detail (all tabs), Viewer, Tactical Map, Heatmaps,
  Rundenanalyse (protocol + notes), Positionsanalyse, Spieleranalyse, Team Analytics,
  Event Timeline, Vergleich (sides), Reports, Einstellungen opened without console errors.
* Bugs found and fixed during the check: round player count collided with the player
  list; literal `<` in page text broke the Positionsanalyse; map id of Lair and
  operator/spawn ids of Noor missing (added to `config/`); win condition now derived.
