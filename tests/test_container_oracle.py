"""S1 GATE: our container must reproduce the reference decompressed stream bit for bit.

Why the pinned third-party parser exists in this repository at all: as a **dev-time
oracle**. It never runs inside the product (docs/PUBLISHING.md). This test is the
proof that our own container implementation - header framing plus chunked zstd
discovery - is correct on real data.

Verified once by hand before this test existed (sky R01):
    frames = 299, payload = 74_492_686 bytes,
    sha256 = 31c0e277186716619bc4971f5f52eedf8512963d4fbef38255d222b47844eeb2

Run just this gate:  pytest -m oracle
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import tempfile
from pathlib import Path

import pytest

from r6analytics.decoder.container import load

REPO_ROOT = Path(__file__).resolve().parents[1]


def _reference_payload(exe: Path, rec: Path, timeout: int) -> tuple[str, int]:
    """Decompress with the oracle into a temp file and hash it (never kept)."""
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "dump.bin"
        proc = subprocess.run(
            [str(exe), "-p", str(rec), "-o", str(out)],
            capture_output=True,
            timeout=timeout,
        )
        if proc.returncode != 0 or not out.is_file():
            raise RuntimeError(
                f"oracle failed for {rec.name}: rc={proc.returncode} "
                f"stderr={proc.stderr[-400:]!r}"
            )
        digest = hashlib.sha256()
        with out.open("rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                digest.update(chunk)
        return digest.hexdigest(), out.stat().st_size


@pytest.mark.oracle
@pytest.mark.real_replay
def test_payload_is_bit_identical_to_reference(
    corpus_files: list[Path], reference_exe: Path, app_config: dict
) -> None:
    timeout = int(app_config["parser"]["timeout_seconds"])
    report: list[dict] = []
    mismatches: list[str] = []

    for rec in corpus_files:
        ours = load(rec)
        ref_sha, ref_size = _reference_payload(reference_exe, rec, timeout)
        entry = {
            "file": rec.name,
            "frames": len(our_frames := ours.frames),
            "payload_size": len(ours.payload),
            "our_sha256": ours.payload_sha256,
            "reference_sha256": ref_sha,
            "identical": ours.payload_sha256 == ref_sha and len(ours.payload) == ref_size,
            "backend": ours.backend,
        }
        report.append(entry)
        if not entry["identical"]:
            mismatches.append(f"{rec.name}: ours={len(ours.payload)}B ref={ref_size}B")
        assert our_frames, f"{rec.name}: no frames decoded"

    out_dir = REPO_ROOT / "out" / "oracle"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "container_gate_report.json").write_text(
        json.dumps(
            {
                "gate": "S1 container bit-exactness",
                "files": len(report),
                "all_identical": not mismatches,
                "total_payload_bytes": sum(e["payload_size"] for e in report),
                "results": report,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    assert not mismatches, "container mismatch vs reference: " + "; ".join(mismatches)
    assert len(report) == len(corpus_files)
