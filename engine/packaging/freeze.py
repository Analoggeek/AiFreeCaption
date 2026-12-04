"""Freeze the engine into ``desktop/build/engine/aicaption-engine/``.

    python engine/packaging/freeze.py          # from the repository root

Run it with the virtualenv that has the engine's dependencies installed
(``pip install -r engine/requirements.txt``), plus PyInstaller.  It must run
on the platform it targets: the result is a folder with the executable and
everything it needs, which ``npm run dist`` copies into the app.

The executable is what the desktop app starts for every command, so it is
built as a folder rather than a single file: a one-file build would unpack a
few hundred megabytes into a temporary directory on every run.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
NAME = "aicaption-engine"
OUT = ROOT / "desktop" / "build" / "engine"
WORK = ROOT / "desktop" / "build" / "pyinstaller"

# Packages whose data files and native libraries are loaded by path at run
# time, so PyInstaller cannot find them from the imports alone.
COLLECT = [
    "aicaption_engine",
    "faster_whisper",
    "ctranslate2",
    "onnxruntime",
    "tokenizers",
    "av",
    "imageio_ffmpeg",  # the FFmpeg binary
    "uharfbuzz",
]


def main() -> int:
    target = OUT / NAME
    if target.exists():
        shutil.rmtree(target)
    command = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onedir",
        "--name",
        NAME,
        "--distpath",
        str(OUT),
        "--workpath",
        str(WORK),
        "--specpath",
        str(WORK),
        "--paths",
        str(ROOT / "engine"),
    ]
    for package in COLLECT:
        command += ["--collect-all", package]
    command.append(str(ROOT / "engine" / "packaging" / "entry.py"))

    done = subprocess.run(command, cwd=ROOT, check=False)
    if done.returncode != 0:
        return done.returncode
    binary = target / (NAME + (".exe" if sys.platform == "win32" else ""))
    size = sum(item.stat().st_size for item in target.rglob("*") if item.is_file())
    print(f"frozen engine: {binary.relative_to(ROOT)} ({size / 1e6:.0f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
