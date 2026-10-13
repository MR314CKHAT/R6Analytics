# Project Spec — R6Analytics (Milestone 1)

Unofficial. Not affiliated with or endorsed by Ubisoft.

## Goal

A **competitive R6 Siege replay analysis platform** with a correct, testable data
foundation: `.rec` parsing → state reconstruction → events → Hard Breacher role
analysis → tests → JSON output.

The differentiator is honesty: every number in the output is backed by an
instrument that was measured to work on this build, or it is explicitly
`UNIMPLEMENTED` with the missing prerequisite named.

## In scope (milestone 1)

1. Own `.rec` **container** decoder (header framing + chunked zstd), verified
   bit-exact against a pinned dev-time oracle on all 27 corpus replays.
2. Measured format documentation with an evidence log (docs/REPLAY_FORMAT.md).
3. Parser-independent ingest boundary + build-specific capability matrix.
4. Normalization: rounds, sides, identity, clock phases, primitive events,
   score-delta outcomes, quality flags.
5. Derivation: phase spans, kill trades (configurable, UNVALIDATED window),
   spatial seam declaration.
6. Roles: ten roles declared, **Hard Breacher** implemented with per-round,
   provisional-flagged assignments.
7. Metrics: capability gate; 11 hard-breacher metrics (4 computing, 7 blocked).
8. Output: JSON document with embedded provenance (parser identity, config hash,
   thresholds, capabilities, quality), player ids pseudonymized by default.
9. Validation: JSONL human labels checked against engine output.
10. CLI: `r6a info | capabilities | analyze | schema | validate`.

## Out of scope (explicitly)

* **Positions/movement decoding** — 119,886 FC-UPDATE packets per round prove
  the data exists; decoding it is a separate research stage (S6 spike). Until
  then everything spatial is behind `derive/spatial.py`.
* Gadgets/utility, damage, DBNO, wall destruction, hits, aim — none are decoded;
  metrics needing them return UNIMPLEMENTED.
* ~~Payload-level decoding of player records/clock/match feedback with our own
  code~~ — done after milestone 1 as stages S2–S5 (docs/REPLAY_FORMAT.md 11-12);
  the production pipeline no longer needs the oracle.
* Live match data, network capture, anything involving the game client.
* Shipping or importing the third-party oracle (docs/PUBLISHING.md).

## Quality bar

* Tests run WITHOUT the corpus and WITHOUT the oracle (they skip, not fail).
* No `.rec` file, no real player identifier ever enters the repository —
  outputs are pseudonymized; the corpus lives outside the repo.
* Every threshold in `config/*.toml` carries a `# why:` comment (measured
  evidence or explicit UNVALIDATED marker).
* Negative tests: UNIMPLEMENTED events must be absent, UNIMPLEMENTED metrics
  must carry no value, publishable output must contain no identifiers.

## Milestone 1 definition of done

See README "Status". All of the above items 1–10 implemented, full test suite
green, example document committed.
