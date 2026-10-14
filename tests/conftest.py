"""Shared test fixtures.

Rules honoured here:
  * Tests must run without the replay corpus: corpus-dependent tests are marked
    `real_replay` and skip when the corpus is absent.
  * Tests must run without the pinned reference parser: oracle tests are marked
    `oracle` and skip when the binary is missing.
  * No replay file and no player identifier is ever committed to this repository.
"""

from __future__ import annotations

import os
import sys
import tomllib
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC = REPO_ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))


@pytest.fixture(scope="session")
def repo_root() -> Path:
    return REPO_ROOT


@pytest.fixture(scope="session")
def app_config() -> dict:
    with (REPO_ROOT / "config" / "default.toml").open("rb") as fh:
        return tomllib.load(fh)


@pytest.fixture(scope="session")
def corpus_root(app_config: dict) -> Path:
    """PRIMARY replay corpus (the game's own, rotating folder), overridable via R6A_REPLAY_ROOT."""
    configured = os.environ.get("R6A_REPLAY_ROOT") or app_config["paths"]["replay_root"]
    return Path(configured)


@pytest.fixture(scope="session")
def corpus_files(corpus_root: Path, app_config: dict) -> list[Path]:
    """A spread sample of the primary corpus (it rotates, so counts are never exact)."""
    if not corpus_root.is_dir():
        pytest.skip(f"replay corpus not available at {corpus_root}")
    files = sorted(corpus_root.rglob("*.rec"))
    if not files:
        pytest.skip(f"no .rec files under {corpus_root}")
    sample = int(app_config["paths"].get("corpus_sample", 30))
    step = max(1, len(files) // sample)
    return files[::step][:sample]


@pytest.fixture(scope="session")
def legacy_corpus_files(app_config: dict) -> list[Path]:
    """The OLD Y10S1 corpus: oracle parity and room-label checks only."""
    root = Path(os.environ.get("R6A_REPLAY_ROOT_LEGACY") or app_config["paths"].get("legacy_replay_root", ""))
    if not root.is_dir():
        pytest.skip(f"legacy replay corpus not available at {root}")
    files = sorted(root.rglob("*.rec"))
    if not files:
        pytest.skip(f"no .rec files under {root}")
    return files


@pytest.fixture(scope="session")
def reference_exe(repo_root: Path, app_config: dict) -> Path:
    """Pinned third-party parser used ONLY as a dev-time oracle."""
    exe = repo_root / app_config["parser"]["exe"]
    if not exe.is_file():
        pytest.skip(f"reference parser not installed at {exe} (run scripts/setup_parser.py)")
    return exe


@pytest.fixture(scope="session")
def own_rounds(corpus_files: list[Path]):
    """Every corpus round decoded ONCE by our own adapter (path -> RawRound)."""
    from r6analytics.ingest.own_adapter import OwnDecoderAdapter

    adapter = OwnDecoderAdapter()
    return {path: adapter.parse_round(path) for path in corpus_files}


@pytest.fixture(scope="session")
def legacy_rounds(legacy_corpus_files: list[Path]):
    """Every legacy (Y10S1) round decoded ONCE by our own adapter (path -> RawRound)."""
    from r6analytics.ingest.own_adapter import OwnDecoderAdapter

    adapter = OwnDecoderAdapter()
    return {path: adapter.parse_round(path) for path in legacy_corpus_files}


@pytest.fixture(scope="session")
def oracle_rounds(legacy_corpus_files: list[Path], reference_exe: Path):
    """Every legacy round parsed ONCE by the dev-time oracle (path -> RawRound)."""
    from r6analytics.config.loader import load_config
    from r6analytics.ingest.reference_adapter import ReferenceParserAdapter

    adapter = ReferenceParserAdapter(load_config())
    return {path: adapter.parse_round(path) for path in legacy_corpus_files}


class CachedParser:
    """`ReplayParser` that serves pre-decoded rounds (keeps corpus tests fast)."""

    def __init__(self, rounds: dict, identity) -> None:
        self._rounds = rounds
        self._identity = identity

    @property
    def identity(self):
        return self._identity

    def available(self) -> bool:
        return True

    def parse_round(self, path: Path):
        return self._rounds[path]

    def parse_match(self, root: Path):
        rounds = [r for p, r in self._rounds.items() if root in p.parents]
        rounds.sort(key=lambda r: (int(r.payload.get("roundNumber") or 0), r.filename))
        return rounds


@pytest.fixture(scope="session")
def live_rounds(own_rounds):
    """Kept for older tests: the primary corpus IS the live folder now."""
    return own_rounds
