"""Dev-time helper: dump the reference decompressed payload for inspection.

NOT part of the product. The pinned third-party parser is a development oracle
(docs/PUBLISHING.md); this script exists so later decoder stages can diff byte
ranges against a known-good stream.

Usage:
    python tools/dev/dump_reference.py                       # one file per match
    python tools/dev/dump_reference.py --all                 # whole corpus
    python tools/dev/dump_reference.py --file path\\to\\x.rec

Output goes to out/oracle/ (git-ignored, never committed).
"""

from __future__ import annotations

import argparse
import hashlib
import subprocess
import sys
import tomllib
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = REPO_ROOT / "out" / "oracle"


def _config() -> dict:
    with (REPO_ROOT / "config" / "default.toml").open("rb") as fh:
        return tomllib.load(fh)


def dump(exe: Path, rec: Path, timeout: int) -> Path:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out = OUT_DIR / (rec.stem + ".payload.bin")
    proc = subprocess.run([str(exe), "-p", str(rec), "-o", str(out)], capture_output=True, timeout=timeout)
    if proc.returncode != 0 or not out.is_file():
        raise SystemExit(f"oracle failed for {rec}: rc={proc.returncode} {proc.stderr[-300:]!r}")
    digest = hashlib.sha256()
    with out.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    print(f"  {rec.name} -> {out.name} ({out.stat().st_size} bytes, sha256 {digest.hexdigest()[:16]}...)")
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--all", action="store_true", help="dump the entire corpus")
    ap.add_argument("--file", type=Path, help="dump a single .rec file")
    args = ap.parse_args(argv)

    cfg = _config()
    exe = REPO_ROOT / cfg["parser"]["exe"]
    root = Path(cfg["paths"]["replay_root"])
    timeout = int(cfg["parser"]["timeout_seconds"])
    if not exe.is_file():
        raise SystemExit(f"reference parser missing: {exe} (run scripts/setup_parser.py)")

    if args.file:
        files = [args.file]
    else:
        files = sorted(root.rglob("*.rec"))
        if not args.all:
            seen: set[str] = set()
            firsts: list[Path] = []
            for f in files:
                match = f.parent.name
                if match not in seen and f.name.endswith("-R01.rec"):
                    seen.add(match)
                    firsts.append(f)
            files = firsts or files
    if not files:
        raise SystemExit(f"no .rec files under {root}")
    for rec in files:
        dump(exe, rec, timeout)
    print(f"done: {len(files)} file(s) -> {OUT_DIR}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
