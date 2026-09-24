# Third-Party Notices

## Runtime dependencies of the shipped engine: NONE

`pyproject.toml` declares `dependencies = []` on purpose:

* **zstd** decompression comes from the Python standard library
  (`compression.zstd`, PEP 784) — hence `requires-python = ">=3.14"`. A
  `ZstdBackend` protocol exists as an escape hatch for a wheel-based fallback,
  but the standard library backend is the default and the only one exercised by
  tests.
* No third-party Python packages are imported by `src/r6analytics/`.

## Dev-time only (not shipped, not committed)

| Component | Where | Purpose | Licence |
|---|---|---|---|
| Pinned third-party replay parser (`r6-dissect` v0.24.0, sha256-verified) | downloaded into `tools/vendor/` by `scripts/setup_parser.py`, **gitignored** | dev-time oracle to verify our own decoder on 27/27 replays | upstream project's licence; see `config/parser_pin.toml` |
| pytest | `.venv` (optional extra `[dev]`) | test runner | MIT |

## Game content

Rainbow Six Siege, all operator/map names and related marks are trademarks of
Ubisoft. This project is unofficial and unaffiliated; operator and map names are
used purely as factual identifiers of observed replay data.

## Corpus

The replay corpus (27 `.rec` files) is private, stays outside the repository and
is never redistributed. Only derived, pseudonymized fixtures are committed.
