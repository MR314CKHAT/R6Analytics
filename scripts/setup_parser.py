"""Fetch, verify and pin the OPTIONAL third-party replay parser (Model A).

Ownership model (docs/PUBLISHING.md):
  * The parser artefact is never committed and never bundled with our product.
  * It is downloaded from a pinned URL in config/parser_pin.toml, verified by
    checksum, and extracted into the git-ignored tools/vendor/ directory.
  * A checksum mismatch aborts setup. There is no silent fallback, because a
    silently-wrong parser would produce silently-wrong analytics.

Usage:
    python scripts/setup_parser.py            # download + verify + extract
    python scripts/setup_parser.py --force    # re-download even if present
    python scripts/setup_parser.py --check    # verify existing install only
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import tomllib
import urllib.request
import zipfile
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
PIN_FILE = REPO_ROOT / "config" / "parser_pin.toml"
VENDOR_ROOT = REPO_ROOT / "tools" / "vendor"
DOWNLOAD_DIR = VENDOR_ROOT / "_download"
CHUNK = 1 << 20


def _digests(path: Path) -> tuple[str, str]:
    md5 = hashlib.md5()
    sha = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(CHUNK):
            md5.update(chunk)
            sha.update(chunk)
    return md5.hexdigest(), sha.hexdigest()


def _download(url: str, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    print(f"  GET {url}")
    with urllib.request.urlopen(url, timeout=120) as resp, dest.open("wb") as out:
        while chunk := resp.read(CHUNK):
            out.write(chunk)


def _load_pin() -> dict:
    with PIN_FILE.open("rb") as fh:
        return tomllib.load(fh)


def _write_pinned_hashes(md5: str, sha256: str) -> None:
    """Rewrite the two hash fields in config/parser_pin.toml in place."""
    lines = PIN_FILE.read_text(encoding="utf-8").splitlines(keepends=True)
    out: list[str] = []
    for line in lines:
        if line.startswith("md5"):
            out.append(f'md5    = "{md5}"\n')
        elif line.startswith("sha256"):
            out.append(f'sha256 = "{sha256}"\n')
        else:
            out.append(line)
    PIN_FILE.write_text("".join(out), encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--force", action="store_true", help="re-download even if archive exists")
    ap.add_argument("--check", action="store_true", help="verify existing install, do not download")
    args = ap.parse_args()

    pin = _load_pin()
    parser = pin["parser"]
    assets = pin["assets"]
    name, version = parser["name"], parser["version"]
    install_dir = VENDOR_ROOT / name
    exe_path = install_dir / assets["executable"]

    print(f"{name} {version} ({parser['license']}, {parser['target']})")

    if args.check:
        if not exe_path.is_file():
            print(f"FAIL: {exe_path} missing")
            return 1
        print(f"OK: {exe_path}")
        return 0

    if exe_path.is_file() and not args.force:
        print(f"  already installed: {exe_path}")
        print("  (use --force to re-download)")
        return 0

    archive = DOWNLOAD_DIR / assets["archive"]
    if args.force or not archive.is_file():
        _download(assets["url"], archive)

    md5, sha256 = _digests(archive)
    print(f"  archive md5    = {md5}")
    print(f"  archive sha256 = {sha256}")

    # 1) Verify against the publisher's own .md5 asset (authoritative).
    published = ""
    md5_asset = DOWNLOAD_DIR / (assets["archive"] + ".md5")
    try:
        _download(assets["md5_url"], md5_asset)
        published = md5_asset.read_text(encoding="utf-8").split()[0].strip()
    except Exception as exc:  # noqa: BLE001 - surface network diagnostics to the user
        print(f"  WARN: could not fetch publisher .md5 ({exc}); using pinned hash only")
    if published:
        if published.lower() != md5.lower():
            print(f"FAIL: md5 mismatch vs publisher ({published} != {md5})")
            return 2
        print(f"  publisher .md5 verified: {published}")

    # 2) Trust-on-first-use pinning, then strict enforcement on later runs.
    pinned_sha = (parser.get("sha256") or "").strip()
    pinned_md5 = (parser.get("md5") or "").strip()
    if not pinned_sha:
        _write_pinned_hashes(md5, sha256)
        print(f"  PINNED sha256 into {PIN_FILE.relative_to(REPO_ROOT)} (first run)")
    elif pinned_sha != sha256 or (pinned_md5 and pinned_md5 != md5):
        print(f"FAIL: archive does not match pinned hashes (pinned sha256={pinned_sha})")
        return 2
    else:
        print("  pinned sha256 verified")

    # 3) Extract fresh and record a provenance manifest.
    install_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive) as zf:
        zf.extractall(install_dir)
        extracted = zf.namelist()
    if not exe_path.is_file():
        print(f"FAIL: expected {exe_path} after extraction; archive holds {extracted}")
        return 3

    # 4) Keep the upstream licence next to the artefact (MIT attribution duty).
    try:
        _download(assets["license_url"], install_dir / "LICENSE")
        print("  wrote upstream LICENSE next to artefact")
    except Exception as exc:  # noqa: BLE001
        print(f"  WARN: could not fetch upstream LICENSE ({exc})")

    manifest = {
        "name": name,
        "project": parser["project"],
        "version": version,
        "license": parser["license"],
        "target": parser["target"],
        "source_url": assets["url"],
        "md5": md5,
        "sha256": sha256,
        "publisher_md5_verified": bool(published) and published.lower() == md5.lower(),
        "installed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "executable": str(exe_path.relative_to(REPO_ROOT)).replace("\\", "/"),
        "extracted": extracted,
    }
    (install_dir / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"  manifest: {(install_dir / 'manifest.json').relative_to(REPO_ROOT)}")
    print("OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())

