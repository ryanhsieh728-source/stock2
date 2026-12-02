"""Vendor the Worker's Python packages into ./python_modules from pylock.toml.

`pywrangler sync` does this normally, but on Windows machines where App Control
blocks the Pyodide venv launcher it fails after writing pylock.toml. This script
finishes the job: download every locked wheel, verify its sha256, unzip it.

    uv run python tools/vendor_worker_deps.py
"""
from __future__ import annotations

import hashlib
import io
import shutil
import tomllib
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TARGET = ROOT / "python_modules"


def main() -> None:
    lock = tomllib.loads((ROOT / "pylock.toml").read_text(encoding="utf-8"))
    if TARGET.exists():
        shutil.rmtree(TARGET)
    TARGET.mkdir()
    for pkg in lock["packages"]:
        wheel = pkg["wheels"][0]
        data = urllib.request.urlopen(wheel["url"], timeout=120).read()
        want = wheel["hashes"]["sha256"]
        got = hashlib.sha256(data).hexdigest()
        if got != want:
            raise SystemExit(f"{pkg['name']}: sha256 mismatch ({got} != {want})")
        zipfile.ZipFile(io.BytesIO(data)).extractall(TARGET)
        print(f"  {pkg['name']} {pkg['version']}  ({len(data) / 1e6:.1f} MB)")
    (TARGET / "pyvenv.cfg").touch()
    print(f"vendored {len(lock['packages'])} packages into {TARGET}")


if __name__ == "__main__":
    main()
