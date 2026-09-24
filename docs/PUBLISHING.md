# Publishing

Unofficial project. Not affiliated with or endorsed by Ubisoft.

## The third-party oracle is never shipped

`scripts/setup_parser.py` downloads a pinned third-party replay parser
(`config/parser_pin.toml`: URL + version + sha256) into `tools/vendor/`, which is
**gitignored**. It is used ONLY as a dev-time oracle to prove our own decoder
produces identical bytes/payloads on the corpus.

Rules:

1. The oracle artefact is never committed, never bundled, never imported from
   `src/` — it is executed as a subprocess by `ingest/reference_adapter.py`
   (kind = "oracle").
2. Any published analysis embeds the parser identity
   (`name, version, sha256, kind`) in `provenance.parser`, so a reader knows
   whether an "own" or "oracle" pipeline produced the document.
3. When stages S2–S4 (own payload decoders) land, `r6a analyze` runs entirely
   without the oracle; the adapter stays dev-only.

## License

Open decision (see `pyproject.toml`: no `license` field on purpose). Until the
owner decides: **all rights reserved by the author**. Before any public release
decide:

* license for our own code (MIT/Apache-2.0/GPL are the usual candidates),
* whether derived golden fixtures (`tests/fixtures/golden/`) may be republished.

## Privacy

* `.rec` files contain third-party player identifiers (profile GUIDs,
  usernames) → the corpus lives OUTSIDE the repo; `.gitignore` blocks `*.rec`.
* Published JSON is pseudonymized by default: ids and usernames become
  `player_1..n` (`io/json_out.py`), `player_id_policy` records which policy was
  used. `--include-player-ids` must only be used for private analyses.
* The example document (`docs/examples/milestone1_output.json`) is generated in
  the default pseudonymized mode and checked by a test for leaks.

## What claims we make

* "Measured" = counted on the 27-replay corpus (evidence in
  docs/REPLAY_FORMAT.md).
* "UNVALIDATED" thresholds are labelled as such in config and repeated in output.
* No competitive-grade claims (win prediction, player rating) are made from
  UNIMPLEMENTED instruments — those metrics say so instead of returning numbers.
