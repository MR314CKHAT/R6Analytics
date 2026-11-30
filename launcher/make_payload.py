"""Build launcher/build/payload.zip: the Python runtime + the app, embedded into R6Analytics.exe.

Layout inside the zip (extracted by the launcher to %LOCALAPPDATA%\\R6Analytics\\runtime-<hash>):

    python/   python.exe, python314.dll, DLLs/, Lib/  (from the Python running this script,
              without tests, IDLE, Tk, ensurepip, site-packages) + python314._pth
    app/      every git-TRACKED file under src/ and config/  (so never replays, out/,
              the database or user-supplied map images - those are ignored by git)

The ._pth file makes the runtime isolated: sys.path = Lib, DLLs, ../app/src only
(no PYTHONPATH, no user site-packages, no site import).

Run with the Python 3.14 that should be shipped:  python launcher/make_payload.py
"""

from __future__ import annotations

import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "launcher" / "build" / "payload.zip"

SKIP_LIB_DIRS = {"test", "idlelib", "tkinter", "turtledemo", "ensurepip", "site-packages", "__pycache__", "pydoc_data", "venv"}
SKIP_DLL_PREFIXES = ("tcl", "tk", "_tkinter", "_test", "xxlimited", "_ctypes_test")
TOP_FILES = ("python.exe", "pythonw.exe", "python3.dll", "LICENSE.txt", "vcruntime140.dll", "vcruntime140_1.dll")


def tracked_app_files() -> list[str]:
    out = subprocess.run(["git", "ls-files", "-z", "--", "src", "config"], cwd=ROOT, check=True, capture_output=True).stdout
    files = [f for f in out.decode("utf-8").split("\0") if f]
    # belt and braces: nothing replay- or user-data-like may ever be shipped
    bad = [f for f in files if f.lower().endswith((".rec", ".sqlite")) or f.startswith("config/map_images/") and not f.endswith("README.md")]
    if bad:
        raise SystemExit(f"refusing to ship: {bad}")
    return files


def main() -> int:
    if sys.version_info[:2] != (3, 14):
        raise SystemExit(f"run this with Python 3.14 (got {sys.version.split()[0]})")
    base = Path(sys.base_prefix)
    dll = f"python{sys.version_info[0]}{sys.version_info[1]}"
    OUT.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with zipfile.ZipFile(OUT, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for name in TOP_FILES + (f"{dll}.dll",):
            src = base / name
            if src.is_file():
                z.write(src, f"python/{name}")
                count += 1
        z.writestr(f"python/{dll}._pth", "Lib\nDLLs\n..\\app\\src\n")
        for f in sorted((base / "DLLs").iterdir()):
            if f.is_file() and not f.name.lower().startswith(SKIP_DLL_PREFIXES) and f.suffix.lower() in (".pyd", ".dll"):
                z.write(f, f"python/DLLs/{f.name}")
                count += 1
        lib = base / "Lib"
        for f in sorted(lib.rglob("*")):
            rel = f.relative_to(lib)
            if not f.is_file() or any(part in SKIP_LIB_DIRS for part in rel.parts[:-1]):
                continue
            if f.suffix.lower() in (".pyc", ".pyo", ".exe"):
                continue
            z.write(f, f"python/Lib/{rel.as_posix()}")
            count += 1
        for rel in tracked_app_files():
            z.write(ROOT / rel, f"app/{rel}")
            count += 1
    print(f"payload: {OUT} ({OUT.stat().st_size / 1e6:.1f} MB, {count} files, Python {sys.version.split()[0]})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
