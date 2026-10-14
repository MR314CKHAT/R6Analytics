# Web app (`r6a web`)

Local, single-user web app on top of the own decoder. Standard library only on the
server (`http.server`, `sqlite3`, `gzip`), no build step on the client (ES modules,
vendored Preact + htm). Everything runs on this machine; nothing is uploaded.

```powershell
.\.venv\Scripts\python -m r6analytics.web            # http://127.0.0.1:8766/
.\.venv\Scripts\python -m r6analytics.web --port 9000 --no-open --verbose
r6a web                                              # same thing through the CLI
```

## Layout

| Part | File | Job |
|---|---|---|
| Server | `src/r6analytics/web/server.py` | routes (`@route`), path checks, static files, JSON errors |
| Store | `src/r6analytics/web/store.py` | SQLite schema v1, queries, notes, import log |
| Summaries | `src/r6analytics/web/summaries.py` | round payload -> rows (`round_summary`, `player_round_rows`, `event_rows`, `position_rows`) |
| Importer | `src/r6analytics/web/importer.py` | background thread: decode, summarize, store, analyse; skips unchanged files |
| Exports | `src/r6analytics/web/exports.py` | CSV / text reports / protocol |
| Entry point | `src/r6analytics/web/__main__.py` | `python -m r6analytics.web` |
| Frontend | `src/r6analytics/web/static/` | `app.js` (router, shell), `views/*.js`, `components/*.js`, `lib/*.js`, `styles.css` |

The database lives at `<paths.out_dir>/web/r6a.sqlite` (default `out/web/`, git-ignored).
It stores every round payload complete (gzip JSON) plus normalized tables:
`matches`, `rounds`, `player_rounds`, `events`, `positions`, `notes`, `imports`,
`settings`, `schema_version`. A schema change bumps `SCHEMA_VERSION`; an older
database is refused with a clear error (delete or move it, then re-import).

Time axis everywhere: seconds since the action phase started (preparation negative
−45..0, action 0..180, post-plant 180..225 ordering only). Values that rest on the
ESTIMATED movement clock are flagged (`estimated = 1` in `events`, `~` in the UI).

## API (all JSON unless noted)

| Method | Route | Notes |
|---|---|---|
| GET | `/api/status` | counts, recent imports, event type counts, replay roots |
| GET/PUT | `/api/settings` | roots, capabilities of the current build; PUT `{extra_roots: [...]}` |
| GET | `/api/browse?path=` | folders under an allowed root (no path -> the roots) |
| POST | `/api/import` | `{folders: [...], force}` -> 202; 409 while one runs |
| GET | `/api/import/status` · POST `/api/import/cancel` | progress of the background job |
| GET | `/api/matches?map=&player=&q=&type=` | match list |
| GET/DELETE | `/api/matches/{id}` | detail (rounds, players, notes) / remove from the database |
| POST | `/api/matches/{id}/reanalyze` | re-decode the folder (if still present) or rebuild the analysis from the store |
| GET | `/api/matches/{id}/analysis` | analysis document (`io/json_out.to_document`) |
| GET | `/api/matches/{id}/protocol` | text protocol of all rounds (text/plain) |
| GET | `/api/matches/{id}/rounds/{n}[?light=1]` | `{meta, payload, notes}`; `light` drops positions/shots/destruction |
| GET | `/api/matches/{id}/rounds/{n}/protocol[?json=1]` | protocol of one round |
| GET | `/api/matches/{id}/rounds/{n}/events` | event rows of one round |
| GET | `/api/events?match=&round=&types=&actor=&map=&rounds=&limit=&offset=` | global, paginated |
| GET | `/api/players[?q=]` · `/api/players/{name}` | totals / every player-round |
| GET | `/api/maps` · `/api/rounds?map=` | maps with counts / rounds of one map (with players and site centre) |
| GET | `/api/positions?rounds=1,2&players=a\|b&match=&t_min=&t_max=&limit=` | `[round_pk, username, t, x, y, z]` samples + sides |
| GET/POST | `/api/notes` · PATCH/DELETE `/api/notes/{id}` | notes, markers, segments (`t`, `t_end`, `category`, `username`) |
| GET | `/api/export/matches/{id}/{json\|csv\|protocol\|report}` | downloads |
| GET | `/api/export/matches/{id}/rounds/{n}/{json\|csv\|protocol\|report}` | downloads |
| GET | `/api/export/players.csv` | all players |

Round numbers in URLs are 0-based (`roundNumber` of the payload); the UI shows R1…

## Security boundaries

* **Bind address** 127.0.0.1 by default. There is no authentication: do not pass
  `--host 0.0.0.0` on a shared network.
* **No uploads, no external services.** Replays are read from disk and never leave the
  machine; the frontend only talks to this server. No AI/analysis service is called.
* **Path validation.** Browsing and importing accept only folders under the allowed
  roots: `paths.replay_root` and `paths.legacy_replay_root` from the config, extra
  roots added under Settings (stored in the database), and folders of matches already
  imported. Every path is resolved (`Path.resolve()`) and must be a directory under one
  of those roots, otherwise 403. Static files are served only from the package's
  `static/` directory (traversal -> 404).
* **Input limits.** JSON bodies up to 1 MB; integers/floats are parsed explicitly and
  clamped (`limit`, `offset`); unknown routes answer 404 with JSON; handler exceptions
  become a JSON 500 without a traceback in the response.
* **No shell access from the frontend.** The API has no endpoint that runs commands;
  the only file system actions are reading replay folders and writing the SQLite
  database.
* **Replay content is data.** Usernames, item names and numbers are rendered as text
  (Preact escapes); nothing from a replay is evaluated or executed.
* **Privacy.** The database contains usernames and profile ids from the replays. It is
  under `out/` (git-ignored). Analysis documents stored for the web app keep player ids
  (`include_player_ids=True`) because the app is local; the CLI default stays redacted.

## What the pages show and where the numbers come from

* **Dashboard** counts from the store; event type counts; recent imports.
* **Matches / Match** `rounds`, `player_rounds` (damage = probable attribution),
  analysis document, protocol (`io/protocol_report.render_round`).
* **Replay Viewer** full round payload: `playerPositions` (estimated clock),
  `matchFeedback`, `healthEvents`, `deployableEvents`, `shotEvents`,
  `destructionEvents`. Background is a 10 m grid in world metres; there are no map
  images in the project.
* **Tactical Map / Heatmaps** `positions` table across rounds of one map; z is made
  relative to each round's site level so one floor filter works across rounds.
* **Positionsanalyse / Team Analytics** derived in the browser from the same samples
  (distance to the site centre = mean of the defenders' spawn positions, zones as in
  the protocol: < 8 / 18 / 35 m).
* **Event Timeline** the `events` table (paginated).
* **Spieleranalyse** `player_rounds` totals; every page states its denominators.
* **Rundenanalyse** protocol lines + notes (`notes` table).
* **Reports** `exports.py`.

Limitations that apply to every page: estimated movement clock (median 1.5 s, p90
18 s), probable damage attribution, no room names on the current build, team-level
reinforcement counter only. See `docs/KNOWN_LIMITATIONS.md` and `FEATURE_STATUS.md`.
