"""DEV-TIME ONLY adapter around the pinned third-party parser.

This is the *oracle* used to validate our own decoders (stages S1-S4). It is not
part of the product, it is never shipped, and nothing above the ingest boundary may
know that it exists.

Its only job: turn `.rec` files into `RawRound` payloads in a schema we can compare
against. Production uses `own_adapter.OwnDecoderAdapter` (kind ``own``); this
adapter is selected only explicitly (`r6a analyze --parser oracle`, tests).
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from ..config.models import Config
from .base import ParserIdentity, RawRound

REPO_ROOT = Path(__file__).resolve().parents[3]
MANIFEST = REPO_ROOT / "tools" / "vendor" / "r6-dissect" / "manifest.json"


class ReferenceParserAdapter:
    """Runs the pinned parser as a subprocess and reads its JSON from stdout."""

    def __init__(self, config: Config, repo_root: Path | None = None) -> None:
        self._config = config
        self._repo_root = repo_root or REPO_ROOT
        self._exe = self._repo_root / config.parser.exe
        self._identity: ParserIdentity | None = None

    @property
    def exe(self) -> Path:
        return self._exe

    def available(self) -> bool:
        return self._exe.is_file()

    @property
    def identity(self) -> ParserIdentity:
        if self._identity is None:
            self._identity = self._read_identity()
        return self._identity

    def _read_identity(self) -> ParserIdentity:
        version = "unknown"
        sha256 = None
        if MANIFEST.is_file():
            try:
                data = json.loads(MANIFEST.read_text(encoding="utf-8"))
                version = str(data.get("version", version))
                raw = data.get("sha256")
                sha256 = str(raw) if raw else None
            except (OSError, json.JSONDecodeError):
                pass
        return ParserIdentity(
            name="r6-dissect",
            version=version,
            sha256=sha256,
            kind="oracle",
            note="dev-time oracle; validates our own decoder, never shipped",
        )

    def parse_round(self, path: Path) -> RawRound:
        if not self.available():
            raise FileNotFoundError(f"reference parser missing: {self._exe}")
        proc = subprocess.run(
            [str(self._exe), str(path)],
            capture_output=True,
            timeout=self._config.parser.timeout_seconds,
            check=False,
        )
        if proc.returncode != 0:
            raise RuntimeError(
                f"oracle failed for {path.name}: rc={proc.returncode} "
                f"stderr={proc.stderr[-400:]!r}"
            )
        try:
            payload = json.loads(proc.stdout.decode("utf-8", errors="replace"))
        except json.JSONDecodeError as exc:
            raise RuntimeError(f"oracle produced invalid JSON for {path.name}: {exc}") from exc
        return RawRound(source_path=path, payload=payload, parser=self.identity)

    def parse_match(self, root: Path) -> list[RawRound]:
        r"""Parse every ``*.rec`` in a match folder, ordered by round number."""
        files = sorted(root.rglob("*.rec"))
        if not files:
            raise FileNotFoundError(f"no .rec files under {root}")
        rounds = [self.parse_round(path) for path in files]
        rounds.sort(key=_round_sort_key)
        return rounds


def _round_sort_key(round_: RawRound) -> tuple[int, int, str]:
    body = round_.payload
    return (
        int(body.get("roundNumber") or 0),
        int(body.get("overtimeRoundNumber") or 0),
        round_.filename,
    )
