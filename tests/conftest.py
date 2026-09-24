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
    """Replay corpus root, overridable via R6A_REPLAY_ROOT."""
    configured = os.environ.get("R6A_REPLAY_ROOT") or app_config["paths"]["replay_root"]
    return Path(configured)


@pytest.fixture(scope="session")
def corpus_files(corpus_root: Path) -> list[Path]:
    if not corpus_root.is_dir():
        pytest.skip(f"replay corpus not available at {corpus_root}")
    files = sorted(corpus_root.rglob("*.rec"))
    if not files:
        pytest.skip(f"no .rec files under {corpus_root}")
    return files


@pytest.fixture(scope="session")
def reference_exe(repo_root: Path, app_config: dict) -> Path:
    """Pinned third-party parser used ONLY as a dev-time oracle."""
    exe = repo_root / app_config["parser"]["exe"]
    if not exe.is_file():
        pytest.skip(f"reference parser not installed at {exe} (run scripts/setup_parser.py)")
    return exe
