# REPLAY FORMAT — VERIFIED EVIDENCE LOG

**Status:** every statement below was produced by running the pinned parser against the
27 real replays in our corpus, or by decoding the raw `.rec` bytes ourselves.
Nothing here is copied from a README, and nothing is assumed.
Raw parser output lives in `out/raw/` (git-ignored).

## 1. Corpus

| Property | Value |
|---|---|
| Files | 27 `.rec` (5 matches): Skyscraper 4, Villa 5, Kafe 4, Club House 6, Theme Park 8 |
| Location | `C:\Levi\r6 games kaosx\` (**outside** the repo; never committed) |
| Game version string | `Y10S1_Alpha02` |
| `code` (build) | `9000883` — between the parser's `Y10S1_3` (8908078) and `Y10S2_1` (9034019) |
| Match type | `2` = Ranked |
| Game mode | `327933806` = Bomb |
| Maps resolve | Skyscraper 276279025182 · Villa 88107330328 · Kafe 1378191338 · Club House 837214085 · Theme Park 199824623654 |

## 2. Container format (verified by direct byte inspection)

* The **header is uncompressed at the start of the file**; the payload follows as zstd.
* Modern replays (Y8S4+) use **chunked** zstd (several concatenated frames), located by
  scanning for the zstd magic `28 B5 2F FD`.
* Header encoding is a sequence of framed strings: `[u8 length][7 × 0x00][ASCII bytes]`,
  alternating key/value. The first key `version` begins at **byte offset 43**; a 43-byte
  magic/preamble precedes it (upstream does not publish its layout, therefore our own
  parser *locates* the props stream by validated framing scan, not by a fixed offset).
* Result of our own decoder: **27/27 files parsed, 0 failures**
  (`src/r6analytics/ingest/header_parser.py`, independently of the Go parser).
* Header keys observed: `version, code, datetime, matchtype, worldid, recordingplayerid,
  recordingprofileid, additionaltags, gamemodeid, roundspermatch, roundspermatchovertime,
  roundnumber, overtimeroundnumber, teamname0/1, startingteamscore0/1, teamscore0/1,
  gmsetting, playerid, playername, team, heroname, alliance, roleimage, rolename,
  roleportrait, playlistcategory, id`.
* `roundnumber` in the file is **0-based** and matches the `-R01..R08` filename suffix.

## 3. Parser toolchain

* Parser: `r6-dissect` v0.24.0 (`fbbc29f`, upstream label "Y10S1 Rauora"), MIT.
* Fetch + checksum verification: `python scripts/setup_parser.py`.
  `sha256 = 00a6f61b7093eb764af06c8086666a04ac107789c6a7a10c48cd201277e711ea`,
  publisher `.md5` `6b539ff2cef1af61f3ed63a7d16ae712` **matched** the published asset.
* `--info` on `...-R01.rec` reproduced our own header decode exactly
  (`Y10S1_Alpha02/9000883`, Skyscraper, Ranked, Bomb, match ID `74f4514d-…`).
* `-o` export succeeded for **27/27** files (153 kB JSON total).

## 4. What each round JSON contains (all 27 rounds, every key present)

Top-level: `gameVersion, codeVersion, timestamp, matchType, map, site, recordingPlayerID,
recordingProfileID, additionalTags, gamemode, roundsPerMatch, roundsPerMatchOvertime,
roundNumber, overtimeRoundNumber, teams, players, gmSettings, playlistCategory, matchID,
matchFeedback, stats`.

### 4.1 Player records — completeness measured over 270 player entries

| Field | Coverage | Verdict |
|---|---|---|
| `profileID` (Ubisoft GUID) | 270/270 | **verified** — use as stable player identity |
| `username` | 270/270 | verified (display only) |
| `operator.name` + `operator.id` | 270/270 | **verified** — per-round operator always known |
| `teamIndex` (0/1) | 270/270 | verified |
| `spawn` | 270/270 | verified, but semantics differ by side (attackers: spawn point e.g. `Warehouse`; defenders: the site label) |
| `roleName` | 186/270 | **optional — ignore it**, redundant with `operator.name` |

### 4.2 Team records

* `teams[i].role` = `Attack`/`Defense` — present every round, derived upstream from operator
  IDs. Verified to **alternate between rounds** (`teamIndex` is not a side).
* `teams[i].score` — cumulative match score; **verified consistent**: in all 5 matches every
  round exactly one team's score increased by exactly 1.
* `teams[i].won` — **UNRELIABLE**: 4 of 27 rounds flag **both** teams as `won: true`.
  Never use it as the primary outcome source.
* `teams[i].winCondition` — present on the winning team in only **6/27** rounds
  (`DefusedBomb` ×4, `DisabledDefuser` ×2). Missing for the other 21 rounds.

### 4.3 `stats[]` — 10 entries per round

`username, score, kills, died(bool), assists, headshots, headshotPercentage, 1vX`.
Cross-checked against the kill feed on all 27 rounds: **0 mismatches** on per-player kills.

## 5. `matchFeedback` — what the parser really emits on our build

Observed across all 27 rounds: `Kill` 199 · `OperatorSwap` 29 · `DefuserPlantComplete` 6 ·
`DefuserDisableComplete` 2.

**Never observed:** `Death`, `DefuserPlantStart`, `DefuserDisableStart`, `LocateObjective`,
`BattlEye`, `PlayerLeave`, `Other`. This confirms the upstream gate
(`if CodeVersion >= Y9S1 { return nil }`, which skips all *message-based* feedback), so
"objective located", "battleye", "player left" and free-text messages are **not available**
on this build. Start-of-plant/disable events are likewise absent → **no plant duration**.

Each entry: `type{name,id}`, `username`, `target`, `headshot`, `time`, `timeInSeconds`,
and for swaps `operator{name,id}`. Verbatim example:

```json
{"type":{"name":"OperatorSwap","id":7},"username":"ive.l","time":"0:16","timeInSeconds":16,"operator":{"name":"Buck","id":92270642474}}
```

### 5.1 Kill feed — verified

* Fields: killer `username`, `target`, `headshot`, `timeInSeconds`.
* `time` is **exactly** `mm:ss` of `timeInSeconds` (0 formatting mismatches in 27 rounds).
* Stored in chronological order; the clock values **decrease** over a round → `timeInSeconds`
  is *remaining* time, not elapsed time.
* 25/27 rounds are monotonically non-increasing. 2 rounds contain a late out-of-order tail
  (e.g. `… 29, 27, 8, 38, 25`) → flagged, never silently re-sorted.

### 5.2 Operator swaps — verified

29 events in 9 rounds, each carrying the username and the **new** operator. All land inside
the preparation window (`0:03 … 0:37`), matching "attacker swaps during prep".
Consequence: a player's operator for a round is not always the roster-header operator.

### 5.3 Defuser events — type/time usable, **attribution is broken**

* 6 `DefuserPlantComplete` + 2 `DefuserDisableComplete`, and they line up exactly with the
  6 rounds whose win condition implies a plant existed (one plant per planted round; disables
  only in the two `DisabledDefuser` rounds) → **the events themselves are consistent**.
* **BUG (proven):** the credited `username` equals `players[0].username` in **8/8** events,
  i.e. defenders get credited with planting. Upstream falls back to player index 0 when its
  4-byte dissect-ID lookup fails on this build. Therefore:
  * ✅ usable: event type + timestamp
  * ❌ unusable: `username` — we can never say *who* planted from this parser
* Plant coverage is low: **6/27 rounds (22%)**.

### 5.4 Raw kill records — independently decoded, **199/199 exact**

The five-byte `59 34 E5 8B 04` hit is only a feedback frame, not a kill. Across
the corpus, 282 structurally similar type-`0` frames resolve to 199 kills plus
83 later/death variants. A verified kill has all of the following inside its
bounded frame:

* `type = 0` (little-endian u32);
* framed killer field `22 D9 13 3C BA [u8 length] [UTF-8 username]`;
* framed target field `22 AC 19 0F 70 [u8 length] [UTF-8 username]`;
* one-byte field `22 C3 5B A4 4E 01 [00|01]`, where `1 = headshot`, `0 = body`;
* no `22 10 EC 19 22` field, which identifies the 83 death/duplicate variants;
* the latest preceding validated four-byte `time` record supplies the countdown.

Decoding these structural invariants plus the preceding tick reproduces the oracle
Kill objects exactly in **27/27 rounds and 199/199 kills**, including ordering,
killer, target, headshot, `timeInSeconds`, and `mm:ss` formatting. The decoder
intentionally does not globally deduplicate killer→target pairs; the death
variant is separated structurally, so a genuine later kill of the same pair is
not silently discarded. Implementation: `src/r6analytics/decoder/match_feedback.py`.

## 6. Clock model (verified)

* `timeInSeconds` is the **current phase countdown**: prep-phase events carry small values
  (`≤ 45`), action-phase events large values (`≤ 169`); `0` means round end.
* Observed range 0…169, consistent with a 180 s action clock. We never assume the phase: the
  prep→action boundary is detected by a sustained upward jump in the countdown
  (threshold configurable), otherwise the phase is recorded as `UNKNOWN` and no timing
  metric is emitted for that event.

## 7. Capability matrix (enforced in code, not just documented)

| Capability | Status | Evidence |
|---|---|---|
| Match/round/map/site metadata | `verified` | all 27 rounds |
| Per-round roster + operator + team + spawn | `verified` | 270/270 |
| Round winner | `derived` | score deltas across the match (reliable) |
| Round win condition | `partial` | 6/27 rounds only |
| `teams[].won` flag | `unreliable` | 4 rounds flag both teams |
| Kill feed (killer/target/headshot/time) | `verified` | 199 kills, cross-checked vs `stats[]` |
| Explicit `Death` events | `unavailable` | never emitted; deaths are derived from kill targets |
| Operator swap | `verified` | 29 events incl. operator payload |
| Plant/defuse **timing** | `verified` | 8 events matching win conditions |
| Plant/defuse **attribution** | `unreliable` | always `players[0]` (8/8) |
| Positions / movement / spacing | `unavailable` | not decoded; upstream lists "movement packets" as *planned* |
| Utility, damage, DBNO, wall destruction, bullets, aim | `unavailable` | not decoded |
| `LocateObjective` / `BattlEye` / `PlayerLeave` / text messages | `unavailable` | gated off for `>= Y9S1` |

## 8. Consequences for the analysis engine

1. Anything spatial (distance, spacing, trade *availability*, map control, breach location,
   execute detection) is **UNIMPLEMENTED** and blocked on a separate position-decoding
   research track — see `docs/KNOWN_LIMITATIONS.md` and `derive/spatial.py`.
2. Round outcome must come from **match-level score deltas**, therefore the primary unit of
   analysis is a **match folder**, not a lone `.rec`. Single-file analysis is still possible
   but its outcome carries `UNRELIABLE`.
3. Plant-based Hard Breacher metrics exist but are flagged `LOW_CONFIDENCE` (22% coverage,
   no attribution) and must never be presented as a stable rate.
## 9. Gate S1 result — our own container is bit-exact

Stage S1 of the roadmap replaces the parser's container work with our own code
(`src/r6analytics/decoder/container.py` + `scanner.py`), standard library only
(``compression.zstd``, libzstd 1.5.7 — no third-party runtime dependency).

Proof (`pytest -m oracle`, report written to `out/oracle/container_gate_report.json`):

| Metric | Value |
|---|---|
| Files compared | **27 / 27** |
| Result | **`all_identical: true`** |
| Total decompressed payload reproduced | **1 605 424 071 bytes** |
| Runtime | 31.6 s for the whole corpus |
| Reference used | pinned `r6-dissect` v0.24.0 (**dev-time oracle only**, never shipped) |

Per-file example (sky R01): 299 zstd frames → 74 492 686 bytes,
our sha256 `31c0e277186716619bc4971f5f52eedf8512963d4fbef38255d222b47844eeb2`
equals the reference sha256 exactly.

Container behaviour on malformed input is intentionally loud, never partial:

| Malformed input | Result |
|---|---|
| missing `dissect` magic | `RecFormatError: missing 'dissect' file magic` |
| no props stream | `RecFormatError: no framed props stream found ...` |
| truncated frame (magic present) | `RecFormatError: zstd frame at offset N did not decode completely` |
| payload with no frame at all | `RecFormatError: no zstd frames found after the header` |

Provenance is structural: every header property is stored as a `StringPair` with the
byte offsets of both key and value, and a test re-reads those offsets from the file
to prove they are real.



## 10. Stage S3 - own roster decoding (partial, verified)

Field framing is uniform across the payload: ``0x22 [4-byte field hash] [u8 length] [value]``.
A record is a run of such fields, terminated by a non-``0x22`` tag (``0x1a``/``0x23``/``0x2f``),
i.e. a protobuf-like nested structure.

### 10.1 player_record -> username + initial operator

| Offset in record | Field hash | Type | Meaning | Verified |
|---|---|---|---|---|
| +0 | `07 94 9B DC` | string | **username** | 270/270 |
| +... | `A2 BD F5 7A` | u64 | operator id minus a small delta (not the id itself) | observed |
| +... | `A9 26 0B E4` | u64 | **operator id at record time** | 250/250 non-swap |

`A9 26 0B E4` is the SAME bytes as the `atk_op_swap` scan pattern - which is why
that pattern reported 10 hits/round but 0 swap events: it matches the operator field
inside every player record, not a swap. Pattern hits are NOT events.

**Operator semantics (measured on R02 sky):** the field is the operator *at record
time*. For players with no OperatorSwap it equals the oracle-reported (final)
operator exactly (250/250). For swap players it is usually the pre-swap pick, but a
same-operator swap can leave it equal to the final one, so equality there is not
asserted. The *effective* operator = initial + swap events (swap decoding is S3-later).

Decoder: `decoder/players.py` (`decode_player_records`). Gate:
`tests/test_players.py` (username 270/270; operator == final on every non-swap player).

### 10.2 header roster (repeated keys)

`playerid / playername / team / heroname / alliance / roleimage / rolename /
roleportrait` each appear **10x** in the header (`RecContainer.props_all`). When the
header `playername` matches the payload username, `team` is correct 202/202. BUT the
join key is unreliable: **68/270 (25%)** header names do not appear in the payload
roster (player renames between header capture and payload capture). Do NOT join
header to payload by username; a stable per-player join key is still to be found.

### 10.3 nested player table (located, NOT parsed)

`profileID` GUIDs are stored as **ASCII** (e.g. `8488afd8-cb5d-...`) and the numeric
player ids as **LE-u64** in a nested table region separate from `player_record`.
Framing is protobuf-like (tags `0x22/0x23/0x1a`, sub-fields with the 4-byte hash).
Parsing this table (profileID, numeric id, spawn, team) requires a proper nested
decoder and is the next S3 step. Until then these fields stay oracle-only.

### 10.4 open for the full own adapter

1. Nested player-table parse -> profileID, numeric id, spawn, team.
2. Reliable header<->payload join key (not username).
3. Operator-swap event decode -> effective (final) operator.
4. Scoreboard (`stats[]`) decode.
