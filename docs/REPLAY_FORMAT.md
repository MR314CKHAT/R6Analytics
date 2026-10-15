# REPLAY FORMAT — VERIFIED EVIDENCE LOG

**Status:** every statement below was produced by running the pinned parser against the
27 real replays in our corpus, or by decoding the raw `.rec` bytes ourselves.
Nothing here is copied from a README, and nothing is assumed.

Sections 1-8 describe what the **dev-time oracle** (r6-dissect v0.24.0) reports;
where our own decoder later proved the oracle wrong, the section says so and points
to sections 11-12, which document the **own decoder** that production now uses.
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
* `teams[i].won` — **UNRELIABLE** (oracle): 4 of 27 rounds flag **both** teams as `won: true`.
  Never use it as the primary outcome source.
* `teams[i].winCondition` — present in only **6/27** rounds (`DefusedBomb` ×4,
  `DisabledDefuser` ×2). **Correction (section 12):** in the 4 `DefusedBomb` rounds the
  oracle puts the condition on the *defending* team, which lost — exactly the 4
  "both won" rounds. The own decoder places it on the actual winner.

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
* 25/27 rounds are monotonically non-increasing. 2 rounds contain a late "out-of-order"
  tail (e.g. `… 29, 27, 8, 38, 25`). **Explained (section 11.6):** that tail is the
  post-plant defuser countdown — both rounds had a plant complete at `0:00`.

### 5.2 Operator swaps — verified

29 events in 9 rounds, each carrying the username and the **new** operator. All land inside
the preparation window (`0:03 … 0:37`), matching "attacker swaps during prep".
Consequence: a player's operator for a round is not always the roster-header operator.

**Correction (section 11.3):** the oracle credits 2 of these 29 swaps to the wrong player
and misses 7 more; the own decoder finds 36 swaps, all consistent with the header.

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
* **Fixed by the own decoder (section 11.4):** attribution is structural there and
  checks out on 19/19 plant/disable sequences.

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
  (`≤ 45`), action-phase events large values (`≤ 169`); `0` means round end. After a
  completed plant a third countdown (45 s defuser timer) starts — see section 11.6.
* Observed range 0…169, consistent with a 180 s action clock. We never assume the phase: the
  prep→action boundary is detected by a sustained upward jump in the countdown
  (threshold configurable), otherwise the phase is recorded as `UNKNOWN` and no timing
  metric is emitted for that event.

## 7. Capability matrix (enforced in code, not just documented)

Machine-readable: `config/parser_capabilities.toml`. "Own" is the production decoder;
"oracle" is what the dev-time reference parser supports (applied as a parser rule).

| Capability | Own | Oracle | Evidence |
|---|---|---|---|
| Match/round/map/site metadata | `verified` | `verified` | 27/27 identical (section 12) |
| Roster: profile id, team, operator with swaps | `verified` | `verified`* | own: 270/270 vs header; *oracle: 11 operators wrong |
| Spawn points | `verified` | `verified` | 135 attackers + 27 sites |
| Team sides | `verified` | `verified` | header `alliance` 270/270 |
| Round winner | `derived` | `derived` | the round's own score delta (header) |
| Round win condition | `partial` | `partial` | bomb outcomes only, 6/27; oracle puts 4 on the loser |
| `teams[].won` flag | `derived` | `unreliable` | own: score delta; oracle: both teams in 4/27 |
| Kill feed (killer/target/headshot/time) | `verified` | `verified` | 199/199 identical |
| Explicit `Death` events | `unavailable` | `unavailable` | deaths are derived from kill targets |
| Operator swap | `verified` | `partial` | own 36 header-consistent; oracle 2 misattributed, 7 missed |
| Scoreboard stats (score/assists/kills/deaths) | `verified` | `partial` | oracle score/assists 0 for 270/270 |
| Plant/defuse **timing** | `verified` | `verified` | 8/8 identical |
| Plant/defuse **attribution** | `verified` | `unreliable` | own 19/19 side+alive; oracle always `players[0]` |
| Plant/defuse **start** (attempts) | `verified` | `unavailable` | own: 19 attempts, 11 aborted |
| Room locations (HUD room label per player over time) | `verified` | `unavailable` | 270/270 players, 8/8 plant/disable in site rooms (11.7) |
| Damage taken / heals (victim side, no source) | `verified` | `unavailable` | health component, 11.8 |
| DBNO (down / revive) | `verified` | `unavailable` | 11.8 |
| Deaths without killer | `verified` | `unavailable` | 11.9 |
| Reinforcements (team pool) | `verified` | `unavailable` | 11.10 |
| Gadget usage (per-player counts, type unknown) | `partial` | `unavailable` | 11.10 |
| Positions (coordinates) / movement / spacing | `unavailable` | `unavailable` | not decoded (section 12.1) |
| Utility, damage, DBNO, wall destruction, bullets, aim | `unavailable` | `unavailable` | not decoded |
| `LocateObjective` / `BattlEye` / `PlayerLeave` / text messages | `unavailable` | `unavailable` | gated off for `>= Y9S1` |

## 8. Consequences for the analysis engine

1. Anything spatial (distance, spacing, trade *availability*, map control, breach location,
   execute detection) is **UNIMPLEMENTED** and blocked on a separate position-decoding
   research track — see `docs/KNOWN_LIMITATIONS.md` and `derive/spatial.py`.
2. Round outcome comes from the round's **own** header score delta (starting score →
   final score), so a lone `.rec` is enough; the match-level sequence remains a fallback
   for payloads without starting scores.
3. Plant-based Hard Breacher metrics exist with medium confidence (22% coverage); the
   planter is named only when `defuser_attribution` allows values (own decoder).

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



## 10. Stage S3 - own roster decoding (first pass)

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

### 10.3 nested player table (superseded by section 11.2)

`profileID` GUIDs are stored as **ASCII** (e.g. `8488afd8-cb5d-...`) and the numeric
player ids as **LE-u64** in a nested table region separate from `player_record`.
Framing is protobuf-like (tags `0x22/0x23/0x1a`, sub-fields with the 4-byte hash).
Parsing this table (profileID, numeric id, spawn, team) requires a proper nested
decoder and is the next S3 step. Until then these fields stay oracle-only.

### 10.4 status

All open points of the first pass are closed in section 11: profile id, numeric
id, spawn and team (11.2), the header join key (11.2 — the numeric player id, not
the username), operator swaps (11.3) and the scoreboard (11.5).

## 11. Stages S3/S4 — the entity model and our own payload decoders

Everything in this section was measured with our own code on the 27-file corpus
and is enforced by tests (`tests/test_entity_decoders.py` on synthetic bytes,
`tests/test_own_adapter.py` and `tests/test_players.py` on the corpus).

### 11.1 Framing: entities and fields

The decompressed payload is a replication stream of **entities** (u64 ids such as
`0xF00E4B2F`) carrying **fields** (4-byte hashes). Implementation: `decoder/framing.py`.

| Tag | Layout | Meaning |
|---|---|---|
| `0x22` | `[hash4] [u8 len] [value]` | field write on the current entity |
| `0x23` | `[entity u64] [hash4] [u8 len] [value]` | field write that selects an entity |
| `0x1a` | `[hash4] [child u64] [class4]` | current entity's field → child entity |
| `0x1b` | `[parent u64] [hash4] [child u64] [class4]` | parent's field → child entity |

Links (`0x1b`) express ownership. That is what makes attribution *structural*: a
player entity points at its scoreboard row, its defuser-interaction entity and so
on — no byte-distance heuristics. The reference parser's 4-byte "dissect id" is
the low half of a child entity of class `33 D8 3D 4F`; its lookups by that id fail
on this build, which explains most of its errors listed below.

### 11.2 Players: entity, ids, team, side (`decoder/players.py`, `decoder/header.py`)

| Item | Location | Verified |
|---|---|---|
| player entity | `1b [P] 27C08DCA [0×12]` right before the `player_record` | 270/270 |
| username | first field of the record (`07949BDC`) | 270/270 |
| profile id | `23 [E] 8A509BD0 24 [36-char GUID]` in the record's segment | 270/270 = oracle |
| numeric player id | `EED445C8 08 [u64]` in the segment | 270/270 = header `playerid` |
| team | header `team`, joined on the numeric id | 270/270 = oracle `teamIndex` |
| side | header `alliance`: `3` = attack, `4` = defense | 135/135 + 135/135 |
| operator at end of prep | header `rolename` | 270/270 = own decode (11.3) |

The **join key is the numeric player id**, not the username (25% of header names
differ from the payload name). The oracle joins wrongly: for 84/270 players it
reports a constant garbage id (`6366317606386794496`, read from a fixed offset)
and drops their header fields (`alliance: 0`, no `heroName`/`roleName`).

### 11.3 Operators, swaps, spawns and the site

* **Initial operator**: record field `A9260BE4` (u64) — the pick at record time.
* **Swaps** are later writes of the same field on the *player entity*:
  `23 [P] F93911F2 08 [u64] 22 A9260BE4 08 [operator]`. All 306 `atk_op_swap` hits
  are accounted for: 270 record fields + 36 swaps. Initial operator with swaps
  applied equals the header `rolename` for **270/270** players.
  The oracle reports 29 swaps: 27 identical to ours, **2 credited to the wrong
  player** (e.g. Club House R05: the Hibana swap belongs to `brewa1107`, not to the
  defender `Kenqu.-` — the former "Hibana side conflict" in `config/operators.toml`)
  and it **misses 7**. Its final operator is wrong for 11/270 players.
* **Spawn** (attackers): child entity of class `ED2C6469` in the record segment,
  `23 [E] AF9899CA [len] [label]` — 135/135 = oracle. Defenders spawn on the site;
  their spawn entity holds a stale label, so the site label is used (oracle convention).
* **Site**: two records per round,
  `1a 90F55E89 [E] A4316A42 23 [E] AF9899CA [len] [label]`, one per team in team
  order, each holding the last site that team defended (empty before it ever
  defended). Rooms are separated by `<br/>`. The round's site is the record at the
  **defending team's** index: 27/27 = oracle.

### 11.4 Defuser: timing and attribution (`decoder/defuser.py`)

* Each player entity owns a **defuser-interaction entity**:
  `1b [P] 27C08DCA [I] B2216BF3` (10 per round).
* An attempt runs on the actor's own `I`: `23 [I] E58C06E9 04 [state]` with state
  `0` = plant, `1` = disable, `2` = idle; every frame then writes the progress
  float `E9A37FEB` and the timer string `22 A9C858D9 [len] "6.976"`, counting down.
* **Complete** = the timer reaches `0.00x`. Completed attempts end at ≤ 0.006 s;
  the closest aborted one stops at 0.059 s (Theme Park R08).

| Check | Result |
|---|---|
| completions vs oracle (type + clock) | 8/8, identical on 27/27 rounds |
| plant/disable attempts found | 19 (11 aborted — the oracle reports none of them) |
| actor on the correct side (plant → attack, disable → defense) | 19/19 |
| actor alive at that clock (kill feed) | 19/19 |
| oracle actor | `players[0]` in 8/8 events |

Two events are decided by elimination and confirm the rule independently: in Theme
Park R06 the planter is the only attacker alive at the plant and the disabler the
only defender alive at the disable; both match.

### 11.5 Scoreboard (`decoder/scoreboard.py`)

`1b [P] EB219B38 [row] 18A591A1` links each player to a scoreboard row, updated
with `23 [row] [hash] 04 [i32]` chains. Values are **match-cumulative**; a row
starts each round at the previous round's final value (continuity checked across
every match).

| Hash | Meaning | Evidence |
|---|---|---|
| `CD9C5D72` | deaths | per-round delta = kill-feed deaths, 270/270 |
| `1CD2B19D` | kills | per-round delta = kill feed 268/270 (the game credits 2 kills to a different player than the feed, e.g. Skyscraper R01) |
| `4D737F9E` | assists | non-zero for 50 entries — the oracle reports 0 for all 270 |
| `ECDA4F80` | score | non-zero for 270 entries — the oracle reports 0 for all 270 |
| `31A3D4D2`, `8310F4F4` | unknown | exposed under their hash only |

### 11.6 Round clock (`time` ticks)

The tick stream shows all three countdowns explicitly, e.g. Kafe R04:
`0 44 43 … 1 0 | 179 178 … 66 65 | 44 44 44 44 43 … 35 34 | 0`
(preparation, action, plant at 65 → 45 s defuser countdown, round end). A plant
can complete after the action clock expired (Villa R05, Theme Park R06: plant at
`0`). `normalize/timeline.py` therefore classifies events after a completed plant
as `post_plant` and keeps `elapsed_action_seconds` monotonic across the plant.
Before, post-plant kills got wrong elapsed times and two rounds were flagged
"out of order".

### 11.7 Room locations — where every player is (`decoder/rooms.py`)

The game shows each player's current room in the HUD ("2F Hallway"). The replay
stores that label as text, so player movement can be followed **room by room**
without decoding coordinates.

* Each player entity owns a **location entity**, linked inside the player's own
  field chain: `23 [P] … 1a 9DEBE8A7 [L] 41360CE6` (270/270 players).
* Every room change is written to it:
  `23 [L] AF9899CA 08 [-1] 26 AF9899CA [index 0] [len] [label] 26 AF9899CA [index 1] 01 00`.
  An empty label means "nowhere" (before spawning, or dead).
* Labels sometimes contain double spaces (`1F  Kitchen Cooking`, `2F  Office`); they
  are normalized to single spaces. 258 distinct labels on the 5 maps.
* A second location entity hangs off a child of the player (`1b [P] FB2CE469 [X]
  D135E272`, then `X.9DEBE8A7`). It follows the player's *view*: attackers' drones
  during preparation, cameras, and spectating after death. It is **not** decoded as
  a position.

| Check | Result |
|---|---|
| players with a room path | 270/270 |
| kills with killer room and victim room | 199/199 |
| actor of a completed plant/disable inside one of the two site rooms | 8/8 |
| defenders whose first room is a site room | most; others start next to it (`2F Hunting Vault`, `2F Reading Room Corridor`) |
| label after the kill-feed death | becomes empty; in 14/199 deaths the body still crosses a room boundary 1-3 s later — those samples are dropped |

`ingest/own_adapter.py` emits `playerRooms` (room changes with clock + phase, cut at
the player's death), `roundEnd` (the tick before the trailing `0` end marker) and
adds `killerRoom` / `targetRoom` to kills and `room` to defuser events.
`normalize/rooms.py` turns this into per-player `path`, `death_room` and
`seconds_in_room` (action + post-plant). `r6a rooms <match>` prints it as text.

### 11.8 Health: damage, heals, DBNO, death (`decoder/health.py`)

Each player entity owns a **health component**: `1b [P] 4154DCC4 [H] 0C98C63F`.
It is updated with `23 [H] [hash] 04 [i32]` chains:

| Hash | Field | Evidence |
|---|---|---|
| `252676C9` | hp | drops with every hit, 0 at death |
| `1149A672` | max hp | 100 / 110 / 125 (speed class) |
| `013FD2DA` | max hp + 20 | 120 / 130 / 145 (overheal cap) |
| `E788F6A5` | state | 0 ok, 1 overhealed (hp > max, 65/66), 2 wounded (hp ≤ 20, 158/158), 3 down (DBNO), 4 dead |

| Check | Y10S1 (27 rounds) | Y11S3 (216 rounds) |
|---|---|---|
| state "dead" == kill-feed death (or death without killer) | 270/270 players | 1463/1464 (the exception reconnected mid-round) |
| downs (DBNO) / revives | 50 / 18 | 368 / 113 |
| deaths without a killer (empty killer field, 11.9) | 0 | 46 |

The component holds only the victim's own values: **who dealt the damage is not
decoded**. `ingest/own_adapter.py` emits `healthEvents` (damage, heal, revive,
down, dead with hp before/after, clock, phase and room) and `Downed` / `Revived`
feedback entries; `normalize/health.py` sums them per player.

### 11.9 Deaths without a killer

A kill record whose killer field is empty (`22 D9133CBA 00`) is a death with no
killer: suicide, fall, own gadget. Never seen on Y10S1; 46 times on Y11S3, each
one matched by the victim's health state switching to "dead". The adapter emits
it as a `Death` entry (the oracle vocabulary's type 1).

### 11.10 Utility: reinforcements and gadget counters (`decoder/utility.py`)

* **Reinforcement pool** — the defending team entity's field `67DE20F8` is written
  with `10` at round start and counts down per reinforcement (a cancelled one gives
  one back). Starts at 10 in 27/27 Y10S1 rounds and 36/36 sampled Y11S3 rounds;
  7–8 reinforcements used per round on average. The reinforcer is **not**
  attributed: interaction-start signals of several defenders overlap.
* **Gadget counters** — the interaction component (`1b [P] E8D1E539 [I] 579FB57B`)
  links item slots of class `9F44690A`; field `14D1BD4F` is the remaining count:
  `4CD6A0C7` operator gadget (Kapkan 4→0, Mute 3→0, Nomad 3→2), `D890B5F7`
  secondary gadget, `EDE5ACBC` drones (attackers). A decrease is reported as a
  use; uses after the player's death: 0/488 (Y10S1), 1/785 (Y11S3 sample). The
  gadget TYPE is not stored in the slot, and some operators count in other fields
  (Solis, Iana, Amaru) → capability `gadget_usage` = partial.
* Not found: wall/hatch destruction, gadget effects, breach completion.

### 11.11 Payload layout: two sections

The decompressed payload is not one chronological stream. Roughly the first 80 %
hold the movement packets (FC-UPDATE) and entity spawn records; the last part is
the **event section** — ticks, kill feed, defuser, rooms, health, swaps, scoreboard.
Everything this project decodes lives in the event section, which is why clock
attribution by "latest preceding tick" is valid. Entity spawn records sit before
the first real tick and carry no usable time.

### 11.12 Ownership map: every declaration form (`decoder/ownership.py`)

"Who" is always the player entity reached by walking parent links upwards.
Besides the two forms in 11.1 (`1b` links, `1a` links inside a `23` chain) the
loadout uses two more, measured on both builds:

| Form | Layout | Carries |
|---|---|---|
| array link | `1e [field] [u32 index] [child] [class]` inside a chain | gadget instances, drones, the reinforcement pool (class `2165E792`) |
| items after a `1b` link | `1b [P] [field] [child] [class]` followed by `22`/`26`/`1a`/`1e` items | the chain continues on **P**; defenders' weapon slots are declared as `1b [I] EDE5ACBC [0] 0 1a 9327A12B [slot] 0EAA2BE0` |

Ignoring the second form is why an earlier probe saw every defender weapon as
unowned. `build_ownership()` scans both once per payload; only ids shaped like
the measured ones (`0x00000000F0xxxxxx`) become edges. Loadout tree of a player
(fields → class): interaction `E8D1E539/579FB57B` → weapon slots
`9327A12B`, `03994083` (`0EAA2BE0`) → weapon `1ED17FD6` / `2F4C6E7B`
(`AF99E10B`) → weapon part `8A836285` (`C45881F6`); gadget slots `4CD6A0C7`,
`D890B5F7`, drone slot `EDE5ACBC` (`9F44690A`) → arrays of deployables (11.14).

### 11.13 Weapons: shots and probable damage attribution (`decoder/weapons.py`)

* Weapon field `77CA96DE` is the **magazine**, `400AC829` beside it the **total**
  ammo (magazine + reserve). A shot decreases both; a reload writes the magazine
  as `1` and then refilled while the total stays (measured on the current build:
  Vector 25→24, then 1, then 26). Shots are therefore the decreases of the
  TOTAL (a burst can fold into one write; the size is kept); counting the
  magazine would turn every reload into a 20-30 round burst. Every shot's weapon
  resolves to a player on both builds.
* Weapon sub-component (`C45881F6`): `B08000A8` 0/1 and `4F6DB478` 0/1 flip
  around reloads, `B6F474A3` ramps 0→75 after a reload - weapon state, not used.
* Slot field `3BD73FC1` 0/1 = item in hand (weapon slots, gadget slots, drone).

**Damage attribution.** The health component (11.8) holds only the victim's
values. The event section is chronological, so a hit sits a few hundred bytes
after the shooter's ammo write - on the current build before or after it. Rule:
credit the hit to the enemy whose shot is nearest within `SHOT_WINDOW_BYTES` =
3000 either way; `probable` when all enemy shots in the window are one player's,
`ambiguous` when several enemies shot.

| Measurement (27 Y10S1 rounds) | Result |
|---|---|
| hp drops with an enemy shot in the window | 683 / 1583 |
| gap shooter-write → hp-write: median / p90 / p99 | 300 / 1985 / 2767 bytes |
| fatal hits: nearest shooter == kill-feed killer | 122 / 133 (92 %) |
| … of the 11 misses, two enemies shooting at once | 7 |
| nearest shot of a *different* enemy within the window (false-positive rate) | 3 / 39 sampled |
| Y11S3: the shot is written before OR after the hit (median signed gap −92 bytes, 45/48 fatal within ±3000) | window made symmetric |
| after that, 14-round samples: attributed fatal hits correct | current build 55/58 (probable 45/47), Y10S1 66/69 (probable 53/53) |
| hits attributed at all | current build 245/482, Y10S1 342/553 |

Unattributed hits are melee, gadgets, explosions, fire, and weapons whose slot
is not declared (rare). Capability `damage_attribution` = **partial**: shown in
the payload (`healthEvents[].attacker` / `attribution`) and `r6a rooms`, kept
out of metrics.

### 11.14 Deployables: gadgets, drones, reinforcements (`decoder/deployables.py`)

Every placeable object is an entity of class `2165E792` declared as an **array
element** (`1e`). The array field names the pool, the owner says whose it is:

| Array field | Kind | Declared under | State writes (`FFFD5262`) |
|---|---|---|---|
| `B010FA49` | gadget | the player's gadget slot (`D890B5F7` secondary, `4CD6A0C7` operator) | 1 placed, 2 removed |
| `42C233E7` | drone | the player's drone slot (`EDE5ACBC`), 2 entities per drone | 1 active, 2 gone, 0 reset at phase change |
| `952DB413` | reinforcement | defending team, 10 elements | element *n* → 1 exactly at the *n*-th pool decrement (11.10) |
| `C9D37776` | drone pool | team, 10 elements | mirrors the attackers' drones |
| `50A98191` | team mirror | team | copies of the players' gadget states |

Measured: Y10S1 round 1 has 82 deployables, Y11S3 round 1 has 90, every
player-owned one resolves to its player. A gadget placed in the action phase is
never placed by a dead player (test). State 2 means **removed** - destroyed or
picked up, the data does not say which, and never by whom.

**Reinforcement attribution - tested and rejected.** The 10 pool elements carry
no wall and no player reference (3 occurrences each: declaration + 2 state
writes, no movement packet). Two attribution rules were measured on all 198
reinforcements of the corpus:

| Rule | exactly one defender fits | none | several |
|---|---|---|---|
| interaction component (`66AC7724` / `6FD528EB` ≠ 0) at the decrement | 27 | 8 | 163 |
| weapon-slot `03994083` in hand (`3BD73FC1` = 1) at the decrement | 84 | 43 | 71 |
| scoreboard score +10/+5 of a defender within 6000 bytes before | 77 | 88 | 33 |

None of these is usable. The interaction END right after the decrement is -
section 17 (2026-10-15).

## 14. Movement section (first ~80 % of the payload): positions, pawns, destruction

Measured on all 27 Y10S1 rounds and a Y11S3 sample. Decoders:
`decoder/pawns.py`, `decoder/movement_clock.py`, `decoder/destruction.py`;
adapter output `playerPositions`, `players[].loadout`, `players[].spawnPosition`,
`destructionEvents`, `movementClock`.

Credit: the packet frame, the spawn-record archetype, the loadout record layout
and the item-name table were cross-checked against the MIT-licensed
[wnc-replay/replay-tool](https://github.com/wnc-replay/replay-tool)
(`docs/BINARY_FORMAT.md`, `analysis/names.go`). The pawn → player binding below
is our own finding: that tool orders pawns by appearance, which does NOT hold on
our corpus (30/202 agreement), and it has no movement clock either.

### 14.1 Packet frame

`[entity u64][u32 size] 60 73 85 FE [type u8][sub u8] [body]` - the entity id
sits 12 bytes before the magic, the body starts 6 bytes after it. Inventory of
Y10S1 round 1 (119 886 packets, all before the first tick): `30/1` 19 777,
`38/1` 15 927, **`B8/3` 15 193 on 11 entities**, `20/4` 14 635, `40/4` 11 734,
`B0/1` 6 326, `30/6` 5 631, `10/4` 4 945, `B8/1` 3 190, `E0/3` 1 616,
`C0/1` 798 (drones), `80/4` 522, `40/1` 278, `C0/31` 272 and `E0/31` 121 (one
per entity: spawns of world objects / gadgets).

### 14.2 Pawn spawn record → player (`decode_pawn_spawns`, `map_pawns_to_players`)

Every player has one record `61 73 85 FE` (482 bytes on Y10S1, 478 on Y11S3):

```
[pawn u64][size u32] 61 73 85 FE [pawn echo u64][0 u32][u32]
[x y z f32×3] [0 ×8] [quat f32×2] 00
[companion u64] 05 00 00 00 [20-byte constant D9 6B D5 F7 56 CE A9 24 51 3B 13 B2 A6 C5 A8 DD 7A 8A C2 8F]
[operator game id u64] [0 u32] [0x17 u32]
24 × [game id u64][slot crc32 u32][category u32]      (category 0x0A weapon, 0x03 gadget)
```

* The **pawn** is the entity whose `B8/3` packets carry the player's world
  position; the companion (`pawn + 0x1C`, referenced by every one of the pawn's
  packets) is its movement component.
* The **operator game id** names the operator the player spawned as (ids from
  `config/game_items.toml`). An operator is unique per side and round, so
  pawn → player is a lookup over the roster's initial operator and prep swaps.
  A player with two records (Iana's hologram) keeps the one with more positions.
* Slots (crc32 of the slot name): `C2C7C124` PrimaryWeapon, `70DAB934`
  SecondaryWeapon, `1DA32C08` OperatorGadget, `AFB455D8` SecondaryGadget,
  `9B559835` Reinforcement; cosmetics and empty slots are ignored. Example:
  Bandit → MP7 / P12 / SHOCK WIRE / NITRO CELL.
* The record also carries the spawn position (`x y z` at magic + 20).

| Check (27 Y10S1 rounds) | Result |
|---|---|
| rounds with all 10 players bound to a pawn | 27/27 (Y11S3 sample: 3/6 full, 3/6 with 9) |
| operator game ids resolved | 292/292 |
| side implied by spawn timing (attackers appear at prep end) == roster side | 266/270 |
| agreement with the independent death-order assignment (pawn track end vs kill-feed death order per team) | 189/199 (its own weak cases: simultaneous deaths, DBNO crawling) |
| attackers' spawn-record positions per spawn label | 13/18 labels within 12 m; 5 labels have 1-3 players whose recorded label does not match where their pawn spawned |
| defenders' spawn positions within a round | ≤ 8 m apart (all on site) |
| loadout names (Y10S1) | primary 284/286, secondary 282/292, operator gadget 280/290, secondary gadget 113/290 |

### 14.3 Positions (`decode_positions`)

`B8 03` packets hold world `x y z` floats at body offset +6 (metres; the z
levels match the floors). Each pawn has hundreds to thousands per round.
`playerPositions[]` keeps about one sample per estimated second (plus the last
one) and the full `sampleCount`. Other position-carrying types (`B8/1`, `B0/1`,
`E0/3`, `C0/1` for drones) are not used yet.

### 14.4 Movement clock - ESTIMATED (`movement_clock.py`)

The movement section carries no tick (the ms clock `1837466C` and all
`1F07EFC9` ticks live in the event section). Elapsed time is interpolated
linearly in payload offset between **anchors**: the first position packet (prep
start, −45 s), the attackers' first packets (action start, 0 s), each dead
player's last packet (the health "dead" clock), and the section's last packet
(round end when the round ended on the action clock). Leave-one-out error on
the death anchors: **median 1.5 s, 90th percentile 18 s** (199 deaths) - packet
rate is not constant (players stand still), so between anchors the estimate
drifts. Every `t` is marked estimated in `movementClock`; no metric uses it.

### 14.5 Wall destruction (`destruction.py`)

World objects (wall panels, hatches, doors) have 5-byte ids; 160 per round get
a `C0 1F` spawn packet with their position. A destruction update is a `40 01`
(small: bullets, melee) or `40 02` (large: breach, shotgun, hammer; the 387-707
byte body is the remaining wall polygon, shrinking per update) packet on such
an object, with **the pawn that caused it at body offset 36**:

| Y10S1, 27 rounds | |
|---|---|
| destruction updates | 7 583 |
| with a pawn → player | 6 993 (92 %) |
| panel position known | 7 583 |

`destructionEvents[]` = player, panel position, large flag, estimated time.
Not decoded: the hole's size and kind (foot hole / head hole / rotation /
vaultable) - that is a geometry rule on the `40 02` polygon, still open.

### 14.6 Still open

* **Rooms on Y11S3**: positions exist now; room labels do not. A
  position → room classifier can be trained from the Y10S1 labels for the maps
  both corpora share (ClubHouse, Kafe, Skyscraper, Villa, Theme Park); the other
  maps have no labels anywhere.
* **Who reinforced which wall**: the reinforcement pool elements carry no wall;
  with positions, the defender standing at a wall during the pool decrement is
  the next candidate rule (needs the estimated clock → position lookup).
* **Trades by distance**: trader ↔ victim distance at the kill (estimated clock).
* **Damage by weapon**: the per-hit amount depends on distance and body part;
  on the corpus a per-weapon amount signature resolved only 20/81 ambiguous
  hits and got 1/2 fatal ones wrong - weapon damage tables alone do not sharpen
  attribution. Weapon names per player are now known (14.2), and with positions
  the shooter–victim distance and aim could.
* Per-entity records that look like operator abilities (`31788A3C/49894157` →
  arrays `6F47BA86[]` / `8B8FD180[]`, `0D6A40C1` float ramps) and defender
  gadget accumulators (`4C37235C/FF8AE162` → `B504BF0F[]`, `5C8373D3`) are
  candidates for the operators that `gadget_usage` misses.

## 13. Build Y11S3_Alpha04 (code 9918362) — what changed

Measured on the game's own replay folder (Steam `MatchReplay`, Oct 2026; the folder
rotates, so counts below are a snapshot of 216 rounds / 31 matches).

| Area | Change | Handling |
|---|---|---|
| header | stream starts with the player groups; new keys `profileid` (per player), `maxnbplayersperteam`, `starttime`, `endtime` | known keys extended, ≤10% unknown keys tolerated |
| map ids | every map has a new `worldid` (Skyscraper 276279025182 → 423767322185) | `config/maps.toml` `world_ids` lists; names via identical spawn labels or site labels |
| match type | `4` appears: 20 rounds/match, no playlist, ~57 custom settings | named "Custom" from that evidence |
| operator swap | chain `A2BDF57A, F93911F2, A9260BE4` instead of `F93911F2, A9260BE4` | swaps are read forward from every player chain |
| player records | a player can be declared again mid-round (reconnect) with operator 0 / no entity | repeated declarations are merged, first wins |
| room locations | the location entity is set once per round (a reference), the per-room label writes are gone | **room paths are unavailable on Y11S3** |
| kill feed | extra field between killer and target; deaths without killer | decoder tolerant; `Death` entries |
| reference parser | r6-dissect v0.24.0 panics (unknown operator Solid Snake) | own decoder only; checks are internal (header, health, scoreboard) |
| shots, deployables | same fields and classes as Y10S1 (`77CA96DE`, `2165E792`, arrays); entity ids `F005xxxx` | unchanged decoders; damage attribution 125/173 hits, fatal 32/38 on a 10-round sample |
| pawn spawn record | 478 bytes (482 on Y10S1); the position field is a placeholder near the origin; Solid Snake's operator id is listed as DIAMOND in the external table; Skopós has two records with no `B8 03` packets | first position packet = spawn; alias in `config/game_items.toml`; mapping prefers the FINAL operator so swaps to/from the same operator are told apart |

Cross-checks on Y11S3 (no oracle): decoded operator == header `rolename` for every
player where both exist (1615/1615); health deaths == feed deaths 1463/1464;
scoreboard deaths == feed deaths 1971/2018 rows (the rest: reconnects and rows of
players without a header entry).

## 12. Stage S5 — the own adapter replaces the oracle

`ingest/own_adapter.py` (`ParserIdentity.kind = "own"`) builds the
oracle-compatible payload from sections 9-11 with the standard library only.
`r6a analyze` uses it by default; `--parser oracle` exists for comparisons.
Gates (`tests/test_own_adapter.py`):

| Gate | Result |
|---|---|
| top-level fields (versions, map, site, mode, ids, timestamps, rounds) | 27/27 identical |
| teams: name, startingScore, score, role | 27/27 identical |
| players: profileID, teamIndex, spawn | 270/270 identical |
| kill feed | 199/199 identical |
| defuser completions (type + clock) | 27/27 rounds identical |
| stats: kills, died, headshots, headshotPercentage, 1vX | 270/270 identical |
| analysis (outcomes, kill events, trades) own vs oracle | 5/5 matches identical |

Documented differences — every one is a measured oracle defect:

| Field | Own decoder | Oracle |
|---|---|---|
| `players[].id` | header `playerid`, 270/270 | garbage constant for 84/270 |
| `players[].operator` | = header `rolename`, 270/270 | wrong for 11/270 |
| `OperatorSwap` | 36, all header-consistent | 29, 2 misattributed, 7 missing |
| `teams[].won` / `winCondition` | from the round's header score delta, on the winner | both teams "won" in 4/27, condition on the loser |
| defuser `username` | owner of the interaction entity | `players[0]` (8/8) |
| `DefuserPlantStart` / `DefuserDisableStart` | emitted (19) | never |
| `stats[].score` / `assists` | scoreboard per-round deltas (+ `scoreboard` block) | 0 for 270/270 |
| `players[]` order | header order | header order with unjoined players moved to the end |

The 1vX rule (undocumented upstream) was reconstructed and reproduces all 7 oracle
entries with no extra ones: a player on the round's winning team who became their
team's last survivor, with X = opponents alive at that moment.

### 12.1 Not decoded

Hits and aim remain `unavailable` (docs/KNOWN_LIMITATIONS.md). Decoded since:
room labels (11.7), health (11.8), reinforcements and gadget counters (11.10),
shots with probable damage attribution (11.13), deployables (11.14), positions,
loadouts and wall destruction with an ESTIMATED clock (14).

## 15. Ids measured on Y11S3 after the web-app import (2026-10-14)

Two ids were missing from the name tables and surfaced as decoder notes on the first
imported matches (`Match-2026-10-14_20-37-49`, `Match-2026-10-14_21-33-49`):

| Id | Where | Resolved as | Evidence |
|---|---|---|---|
| `417890697769` | header map id (`map.id`) | **Lair** (`config/maps.toml`, `config/game_items.toml` already listed it) | 9 rounds; sites `2F Master Office, 2F R6 Room` / `1F Bunks, 1F Briefing` / `B Lab Support, B Lab`, spawns `Shooting Range`, `Gate`, `Lift`, `Dock` |
| `456757346397` | player operator id | **Noor** (`config/operators.toml`, defence) | header `rolename = NOOR`, `alliance` defence, 2 player-round entries |
| `445003708757` | operator game id in the pawn spawn record (14.1) | Noor's pawn (`config/game_items.toml`, kind `operator`) | the only spawn record of R01 whose operator id was unknown; its player is the one with rolename NOOR; 1032 position packets; its loadout ids are not in the item table (names stay `null`): primary `452023047367`, secondary `455522585083`, operator gadget `445464353362`, secondary gadget `445003709047`, reinforcement slot `445003709062` |

Win conditions are not stored in the header on either build; since this date the
adapter derives them from decoded events (defuse, elimination, bomb, time) and leaves
the field absent otherwise (`derive_win_condition`, docs/KNOWN_LIMITATIONS.md).

## 16. Attacker reference near health updates: negative result (2026-10-15)

Question: does the health decrease of a victim reference the attacker? Method: for
every fatal hit (the victim's last hp decrease before its kill record) count, per
relative byte offset, how often (a) the killer's player entity id and (b) any entity
owned by the killer (ownership map, weapons and gadgets) occur within ±1200 / ±1500
bytes, versus the same ids of other players.

| Probe | Fatal hits | Killer-id occurrences | Best relative offset |
|---|---|---|---|
| player entity id (u32/u64 LE) | 144 | 10 in total, scattered | 1 occurrence, 0 for others |
| killer-owned entities (u32/u64 LE) | 190 | 2 602 vs 8 172 for other players (proportional to entity counts) | 4 vs 2 |

No relative offset stands out: the health chain does not reference the attacker,
its weapon or its gadget. Damage attribution therefore stays the shot-proximity
rule of 11.13 (measured 85 % on fatal hits).

## 17. Reinforcement attribution by the interaction end (2026-10-15)

Question: the in-game replay shows who is reinforcing; where is that in the file?
Everything was measured on the Y11S3 Steam folder (4 matches, 42 rounds, 352 pool
decrements of 11.10), timing by BYTE distance inside the event section, which is
the stream the pool write itself lives in (the estimated movement clock is too
coarse for this).

**Tried and rejected** (each on >= 150 decrements, baseline: a random preparation
second is within 1.5 s of a decrement in 30 % of cases):

| Candidate | Result |
|---|---|
| per-player state fields `6FD528EB` (phase 0-5) / `66AC7724` (kind 0-4) / `A4DC8DD4` as a STATE at the decrement | generic action states, hundreds of runs per round; every defender starts the round in kind 2/3; runs end at a decrement no more often than chance |
| the per-player interaction entity of the defuser (`decoder/defuser.py`, class `B2216BF3`) | carries only plant (state 0, 7 s) and disable (state 1, 7 s) countdowns; 0 of 231 decrements have a countdown ending nearby |
| ownership edges (new entities) within [-6, +1] s of a decrement | nothing above baseline |
| world-object movement packets `C0 08` (pawn reference at body offset 39) | gadget attachments to wall panels by both sides, 117 vs 272 decrements, timing unrelated |
| scoreboard `score` increases (+10 dominant) within +-6000 bytes | flat gap histogram, 4/11 agreement with other rules |
| reinforcement slot (`0EAA2BE0` / `03994083`) in hand (`3BD73FC1 = 1`) at the decrement | 93 of 156 decrements have several defenders holding it |
| packet gap in the position stream (the earlier rule, 43 % unique) | 27/32 agreement with the rule below where both pick; superseded |

**Found.** The reinforcer's interaction component (link `E8D1E539`, class
`579FB57B` under the player, the same component that owns the weapon and gadget
slots) writes one reset chain shortly after the pool write:

```
23 [component] 66AC7724 04 00000000   (kind = 0)
22             6FD528EB 04 00000000   (phase = 0)
22             EBF61650 08 0..0       (target = none; absent in ~25 %)
22             5118B327 01 01
22             EA5F1410 01 01
```

| Measurement (352 decrements) | Result |
|---|---|
| gap pool write -> reinforcer's reset | 200-1400 bytes, peak 400-800 (2000-byte window) |
| another defender's reset in the same window | ~1 % per defender and 250-byte bucket |
| exactly one defender with a reset in the window (`probable`) | 267 (76 %) |
| two defenders (`ambiguous`, nearest picked, both listed) | 72 (20 %) |
| none | 13 (4 %); mostly two walls finishing within ~2 s, where the pool is written twice before either reset |
| agreement with the independent in-hand signal (slot `03994083` field `3BD73FC1` 1 -> 0 within 1000 bytes after the decrement; exists in 45 % of the cases because players keep the next reinforcement in hand) | probable 143/143, ambiguous 25/33 |
| reinforcements per defender per round | 1-6 (the pool is shared since the team-pool change; no per-player cap) |

A wider window for bunched decrements (first write may take a reset after the
second write) was tried: it only moved probable attributions to ambiguous and
recovered one decrement, so the window stays fixed. The kind/phase values do not
tell reinforcing from other interactions (the same reset chain closes every
interaction), so the START of a reinforcement, cancelled reinforcements and
"in cams" remain unknown. Decoder: `decoder/interactions.py`
(`decode_interaction_ends`, `attribute_reinforcements`), payload
`reinforcementEvents[].confidence` = `probable` / `ambiguous` / absent, player
totals count `probable` only. No oracle names the reinforcer: capability
`reinforcement_attribution` = **partial**.

### 17.1 "In cams" / "in a drone": not found (2026-10-15)

The in-game replay shows when an operator is in cameras or a drone. Probes on the
Y11S3 Steam folder (2 rounds each, event section and movement section):

| Candidate | Result |
|---|---|
| any 4/8-byte field value or `1b` link child equal to a player entity id | none, apart from the roster (numeric player id written once on the player's own component at round start) |
| the same for pawn ids and numeric player ids | none |
| the two drone deployable entities per attacker (11.14) | only the state field `FFFD5262` (1 / 0 / 2), written at deployment, nothing while driving |
| the spawn record's companion entity (14.2) | writes no movement packets at all |
| F0 entities with movement packets that are not pawns | spawn type `F8 1F` with the pawn id at body offset 44 = the player's **weapons** (packets `30 01` / `38 01` / `10 04` while in hand: a defender's two weapon entities have complementary packet episodes); `C0 1F` / `E0 1F` entities without an owner stream `40 04` packets continuously from spawn to round end (default cameras / world gadgets?) |

So possession is not written as a reference, and a camera does not say who is
looking through it. A defender in cams is at best "pawn standing still with no
weapon in hand", which also describes reinforcing or being idle - not decoded.
