# Architecture

Layering, strictly one-directional (each layer may only import layers ABOVE it):

```
decoder/    own .rec reader: container, zstd chunks, byte patterns, entity framing,
            header, players/swaps, kill feed, defuser, scoreboard, site
ingest/     parser-facing boundary: RawRound + CapabilitySet; own_adapter (default),
            reference_adapter (dev-time oracle only)
model/      normalized entities, events, facts, quality flags, queryable state
normalize/  raw payload -> RoundInfo, identity, clock phases, primitive events
derive/     derived facts (phases, trades) + the spatial SEAM
maps/       map/site registry (measured labels only; geometry unimplemented)
roles/      per-round role assignment (10 declared, Hard Breacher implemented)
metrics/    capability-gated metric evaluation (implemented | unimplemented)
analysis/   orchestration into one MatchAnalysis object
findings/   interpretations, generated from metrics with caveats
validation/ JSONL human labels vs engine output (never feeds analysis)
io/         JSON document serialization (+ player-id pseudonymization)
cli.py      r6a info|capabilities|analyze|schema|validate
```

## Rules

1. **Dependency direction**: `cli -> analysis -> {normalize, derive, roles, metrics}
   -> model -> config`. Nothing imports downward (e.g. `model` never imports
   `normalize`).
2. **The parser is behind a boundary.** Everything above `ingest/` consumes
   `RawRound`; no payload key or byte pattern appears above that line. Our own
   decoders (S1–S5, `ingest/own_adapter.py`) replaced the dev-time oracle
   adapter as the default without touching higher layers.
3. **Capabilities gate values.** `metrics/` checks `requires` against the
   resolved `CapabilitySet` BEFORE computing. Not `verified`/`derived` → the
   result is `status=unimplemented` with `reason` + `missing_capabilities`.
   The set is resolved per build AND per parser kind: the oracle's measured
   weaknesses are parser rules in `config/parser_capabilities.toml`.
4. **Thresholds live in config.** Every number that affects output is in
   `config/*.toml` with a `# why:` comment, reachable via `Config.thresholds_used()`
   and embedded into every published document.
5. **Facts, derived facts and interpretations are separate types**
   (`model/facts.py`) and separate arrays in the output. An interpretation
   always lists `supporting`, `caveats` and `thresholds`.
6. **Missing data is named, never filled.** Quality flags (`model/quality.py`),
   `UNIMPLEMENTED_EVENT_KINDS` and metric `reason` strings are the three places
   where absence is recorded.
7. **The spatial seam** (`derive/spatial.py`): all position-dependent logic goes
   through queries that currently return `available=false`. No code outside the
   seam may assume coordinates exist.

## Why the reference parser is not a dependency

`scripts/setup_parser.py` downloads a pinned third-party parser used ONLY to
cross-check our decoder during development (see docs/PUBLISHING.md). It is
gitignored and never imported by `src/` except by the dev-only reference
adapter (as a subprocess). `r6a analyze` runs entirely on our own decoders
(stages S1–S5 done); `--parser oracle` exists for comparisons.
