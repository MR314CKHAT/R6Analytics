# R6Analytics

Competitive replay analytics engine for **Rainbow Six Siege** `.rec` files.
Unofficial project — not affiliated with or endorsed by Ubisoft.

## What this is

A pipeline that turns local `.rec` replays into an auditable JSON analysis:

```
.rec -> decoder/ (own container + payload decoders) -> ingest/ (RawRound boundary)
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

.\.venv\Scripts\python -m pytest            # unit tests (no corpus needed for most)
.\.venv\Scripts\python -m r6analytics.cli info
.\.venv\Scripts\python -m r6analytics.cli capabilities
.\.venv\Scripts\python -m r6analytics.cli analyze <folder-with-.rec> --out out\result.json
.\.venv\Scripts\python -m r6analytics.cli rooms <folder-with-.rec> --round 3   # who was where, room by room
.\.venv\Scripts\python -m r6analytics.cli protocol <folder-with-.rec> --round 7     # who did what, when, where - as text
.\.venv\Scripts\python -m r6analytics.cli positions <folder-with-.rec> --out pos.json   # x/y/z tracks, loadouts, wall hits

# optional, DEV ONLY: pinned third-party parser as a comparison oracle
.\.venv\Scripts\python scripts\setup_parser.py
.\.venv\Scripts\python -m r6analytics.cli analyze <folder> --parser oracle --out out\oracle.json
.\.venv\Scripts\python -m r6analytics.cli schema
.\.venv\Scripts\python -m r6analytics.cli validate <result.json> <labels.jsonl>
```

The replay corpus lives OUTSIDE the repository: `paths.replay_root` in
`config/default.toml` points at the game's own `MatchReplay` folder (current build,
Y11S3); `paths.legacy_replay_root` (`C:/Levi/r6 games kaosx`, Y10S1) is used only by
oracle-parity and room tests. Override with `R6A_REPLAY_ROOT`. `.rec` files are never
committed.

## Web app (local)

A local web app wraps the same decoder: import, match list, replay viewer, tactical map,
heatmaps, player/team analytics, round review with notes, exports. Server = standard
library only (`http.server` + `sqlite3`), frontend = plain ES modules (no build step).

**Just the exe (Windows):** download `R6Analytics.exe` (about 11 MB) and double-click
it - nothing else to install, no console. It carries its own isolated Python 3.14
runtime plus the app; the first start extracts them to
`%LOCALAPPDATA%\R6Analytics\runtime-<hash>` (a few seconds; a newer exe replaces the
old runtime). Database, log (`launcher.log`) and map images live in
`%LOCALAPPDATA%\R6Analytics\data` and survive updates. It opens the browser and
puts an "R6" icon in the tray (right-click: Open / Open data folder / Show log /
Quit). A second double-click only opens the browser. Quitting, or the launcher
ending in any way, stops the server (Windows job object). Replays are read locally
from the game's MatchReplay folder; nothing is uploaded. Windows SmartScreen may
warn on the first start because the exe is unsigned ("More info" -> "Run anyway").

Inside the project folder (next to `src/`) with a Python >= 3.14 available
(`.venv`, `py` launcher or PATH) the exe runs that checkout instead
(`PYTHONPATH=src`, database `out/web`). Source: `launcher/R6Analytics.cs`,
`launcher/make_payload.py` (packs the local Python 3.14 without tests/IDLE/Tk plus
the git-tracked `src/` and `config/` - never replays, `out/` or map images);
rebuild with `powershell -ExecutionPolicy Bypass -File launcher\build.ps1` (uses the
C# compiler that ships with Windows, nothing is downloaded).

```powershell
.\.venv\Scripts\python -m r6analytics.web          # starts http://127.0.0.1:8766/ and opens the browser
.\.venv\Scripts\python -m r6analytics.web --port 9000 --no-open
.\.venv\Scripts\python -m r6analytics.cli web      # same via the CLI
```

* **Requirements:** Python >= 3.14 and the editable install above; a current browser
  (Chrome/Edge/Firefox). No Node, no internet.
* **Port:** 8766 by default (`--port`), bound to 127.0.0.1 only. The old 2D viewer on
  8765 (`tools/viewer`) is unrelated. If the port is taken: `error: cannot bind` ->
  pick another port.
* **UI language:** English (the text protocol too).
* **Match tags and statistics scope:** every match carries a tag (ranked, scrim,
  official, custom, casual, other; set from the playlist at import, editable in the
  Matches list). Settings -> Statistics scope picks the tags that count for the
  Players page, the dashboard and the players CSV, and can narrow that further to
  single ticked matches (a scrim block, one tournament, ...).
* **Tracked players:** Settings -> Tracked players lists your team; the Players page
  then hides randoms by default (toggle). Totals still use every round.
* **Map images and rooms:** drop blueprint images into `config/map_images/` and
  calibrate them under Settings -> Map images (world coordinates of the image edges);
  the canvas views draw them behind the paths. Under Settings -> Rooms you draw room
  polygons per map once; room names then appear in the protocol, viewer, positioning
  and event timeline. The app ships no images (copyright).
* **Import:** Matches -> "Import replays" -> browse the allowed replay roots ->
  tick match folders -> start. Runs in the background (progress in the sidebar), ~5-15 s
  per round, unchanged files are skipped, errors are listed per file, cancel any time.
  Other roots: Settings -> Replay folders. Re-decode after a decoder update with
  "re-analyse" or the "re-decode" checkbox.
* **Database:** `out/web/r6a.sqlite` (SQLite, WAL; `--data-dir` to move it). Holds every
  decoded round (gzip JSON) plus events/positions/player-round tables and notes. It
  contains usernames; `out/` is git-ignored. Delete the file to start over; an older
  schema version is migrated forward automatically (v1 -> v2 adds match tags).
* **Limitations (shown in the UI as well):** movement times are ESTIMATED (median 1.5 s,
  p90 18 s), damage source is "probable" (nearest enemy shot), no room names on the
  current build (distance to the site centre + floor band instead), no map images (10 m
  grid in world metres), the reinforcer is "probable" (interaction end), the wall unknown. Details:
  [FEATURE_STATUS.md](FEATURE_STATUS.md), [docs/WEBAPP.md](docs/WEBAPP.md).
* **Troubleshooting:** page stays on "lädt …" -> open the browser console, reload with
  Ctrl+F5 (modules are served with `no-cache`); "Server nicht erreichbar" in the sidebar
  -> the Python process stopped, restart it; import shows 403 -> the folder is outside the
  allowed roots, add it under Settings; a match without "Analysis" -> the analysis
  failed, the error is shown under Data quality, "re-analyse" retries.

## Documentation

| Document | Contents |
|---|---|
| [docs/PROJECT_SPEC.md](docs/PROJECT_SPEC.md) | goals, non-goals, milestone definition |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | layering rules and dependency direction |
| [docs/REPLAY_FORMAT.md](docs/REPLAY_FORMAT.md) | measured format facts + evidence log |
| [docs/DATA_MODEL.md](docs/DATA_MODEL.md) | facts vs derived vs interpretations |
| [docs/ROLE_MODEL.md](docs/ROLE_MODEL.md) | the ten roles and what implements them |
| [docs/KNOWN_LIMITATIONS.md](docs/KNOWN_LIMITATIONS.md) | what is UNIMPLEMENTED and why |
| [docs/WEBAPP.md](docs/WEBAPP.md) | the local web app: layout, API, security boundaries |
| [FEATURE_STATUS.md](FEATURE_STATUS.md) | web app feature matrix (implemented / partial / impossible) |
| [docs/PUBLISHING.md](docs/PUBLISHING.md) | licensing, oracle exclusion, privacy |
| [docs/THIRD_PARTY_NOTICES.md](docs/THIRD_PARTY_NOTICES.md) | third-party components |
| [docs/examples/milestone1_output.json](docs/examples/milestone1_output.json) | real example output |

## Status (milestone 1 + stages S2-S5)

* **The pipeline runs on our own code only** (Python standard library): container
  (bit-exact on 27/27), kill feed (199/199), roster, operator swaps, scoreboard,
  site and defuser are decoded by `src/r6analytics/decoder/`. The third-party
  parser is a dev-time oracle for tests and `--parser oracle` comparisons.
* Our decoder matches the oracle wherever the oracle is right and fixes it where
  it is measurably wrong: plant/defuse attribution (oracle: always `players[0]`),
  operator swaps (2 misattributed, 7 missed), player ids (84/270 garbage),
  win flags (4/27 "both won"), scoreboard score/assists (always 0). Evidence:
  [docs/REPLAY_FORMAT.md](docs/REPLAY_FORMAT.md) sections 11-12.
* **Room-by-room tracking**: every player's path through the map (the game's
  room labels, e.g. `2F Hallway`), the room of every kill, plant and disable, and
  time spent per room. `r6a rooms` prints it readably; `analyze` puts it in the
  JSON (`rounds[].rooms`).
* **Health**: every hit taken (hp before/after), heals, downs (DBNO), revives and
  deaths without a killer - per event and summed per player (`rounds[].health`).
* **Utility**: reinforcements used per round (team) with the probable reinforcer, and per-player gadget uses
  (operator gadget, secondary gadget, drones - experimental, type not decoded).
* **Shots and damage dealt**: every shot per player (magazine decreases), and
  each hit credited to the enemy whose shot is nearest before it (`probable`,
  92 % agreement with the kill feed on fatal hits; `r6a rooms` shows the sums).
* **Deployables**: gadgets and drones placed / removed per player with clock and
  room (removed = destroyed or picked up; the destroyer is not in the data).
* **Protocol** (`r6a protocol`): per round and player, as text - loadout, spawn,
  where they were (distance to the site and floor, every 15 s), shots, hits dealt
  and taken (probable attribution), kills with distance, gadgets placed and lost,
  wall hits, defuser, DBNO; preparation and action phase separately; every
  estimated or probable value says so.
* **Positions**: every player's world x/y/z track from the movement section,
  spawn position and loadout (weapon and gadget names); the time of a sample is
  estimated (the movement section has no clock), see REPLAY_FORMAT 14.
* **Wall destruction**: who hit which wall panel where (hole size and kind not
  decoded, time estimated).
* **Newer game version Y11S3** (the game's own `MatchReplay` folder) is supported;
  there the replay no longer records room changes, so room paths are Y10S1-only.
* Clock model knows the post-plant defuser countdown; outcomes come from each
  round's own header score delta (single files work).
* Full analysis pipeline producing validated JSON with embedded provenance.
* Hard Breacher role wired end-to-end; the other nine roles are **declared** with
  explicit reasons for not being implemented.
* 11 of 11 hard-breacher metrics exist; 4 compute values, 7 are blocked by
  missing capabilities and say so.
* Exact coordinates, utility and destruction: **research** (stage S6b, see
  `derive/spatial.py` and REPLAY_FORMAT 12.1).
