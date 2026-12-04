"""Locating shared resources and per-user data directories.

The engine runs in three environments and has to find the bundled font pack
and style presets in all of them:

* development checkout (``engine/`` next to ``shared/``),
* a PyInstaller bundle (``_MEIPASS/shared`` or ``<exe>/../shared``),
* an Electron installation (``resources/shared`` passed via ``--shared-dir``).
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

APP_DIR_NAME = "AICaptionPro"


def _candidate_shared_dirs(shared_dir: str | os.PathLike[str] | None = None) -> list[Path]:
    candidates: list[Path] = []
    if shared_dir:
        candidates.append(Path(shared_dir))
    env = os.environ.get("AICAPTION_SHARED_DIR")
    if env:
        candidates.append(Path(env))

    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(Path(meipass) / "shared")

    exe_dir = Path(sys.executable).resolve().parent
    candidates.extend([exe_dir / "shared", exe_dir.parent / "shared", exe_dir.parent.parent / "shared"])

    here = Path(__file__).resolve()
    candidates.extend([here.parents[2] / "shared", here.parents[1] / "shared"])
    candidates.append(Path.cwd() / "shared")
    return candidates


def find_shared_dir(shared_dir: str | os.PathLike[str] | None = None) -> Path | None:
    """Return the first directory that contains the shared data files."""
    for candidate in _candidate_shared_dirs(shared_dir):
        if (candidate / "caption-styles.json").is_file():
            return candidate
    return None


def require_shared_dir(shared_dir: str | os.PathLike[str] | None = None) -> Path:
    found = find_shared_dir(shared_dir)
    if found is None:
        raise FileNotFoundError(
            "Shared resources (caption-styles.json) were not found. "
            "Pass --shared-dir or set AICAPTION_SHARED_DIR."
        )
    return found


def find_fonts_dir(
    fonts_dir: str | os.PathLike[str] | None = None,
    shared_dir: str | os.PathLike[str] | None = None,
) -> Path | None:
    """Locate the bundled font pack."""
    if fonts_dir:
        path = Path(fonts_dir)
        return path if (path / "fonts.json").is_file() else None
    env = os.environ.get("AICAPTION_FONTS_DIR")
    if env:
        path = Path(env)
        if (path / "fonts.json").is_file():
            return path
    shared = find_shared_dir(shared_dir)
    if shared and (shared / "fonts" / "fonts.json").is_file():
        return shared / "fonts"
    for candidate in _candidate_shared_dirs(shared_dir):
        path = candidate / "fonts"
        if (path / "fonts.json").is_file():
            return path
    return None


def default_data_dir() -> Path:
    """Per-user data directory (models, cache) used when none is given."""
    env = os.environ.get("AICAPTION_DATA_DIR")
    if env:
        return Path(env)
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    return base / APP_DIR_NAME


def models_dir(data_dir: str | os.PathLike[str] | None = None) -> Path:
    base = Path(data_dir) if data_dir else default_data_dir()
    return base / "models"


def cache_dir(data_dir: str | os.PathLike[str] | None = None) -> Path:
    base = Path(data_dir) if data_dir else default_data_dir()
    return base / "cache"


def ensure_dir(path: str | os.PathLike[str]) -> Path:
    directory = Path(path)
    directory.mkdir(parents=True, exist_ok=True)
    return directory
