"""Locating shared resources and per-user data directories."""

from __future__ import annotations

import pytest

from aicaption_engine import paths


def test_find_shared_dir(shared_dir, tmp_path, monkeypatch) -> None:
    monkeypatch.delenv("AICAPTION_SHARED_DIR", raising=False)
    assert paths.find_shared_dir(shared_dir) == shared_dir
    assert paths.find_shared_dir() == shared_dir  # next to the engine
    assert paths.require_shared_dir() == shared_dir
    monkeypatch.setenv("AICAPTION_SHARED_DIR", str(shared_dir))
    assert paths.find_shared_dir() == shared_dir
    monkeypatch.setattr(paths, "_candidate_shared_dirs", lambda _directory=None: [tmp_path])
    assert paths.find_shared_dir() is None
    with pytest.raises(FileNotFoundError):
        paths.require_shared_dir()


def test_find_fonts_dir(shared_dir, tmp_path, monkeypatch) -> None:
    monkeypatch.delenv("AICAPTION_FONTS_DIR", raising=False)
    fonts = shared_dir / "fonts"
    assert paths.find_fonts_dir(fonts) == fonts
    assert paths.find_fonts_dir() == fonts
    # An explicit directory is taken at face value: no silent fallback.
    assert paths.find_fonts_dir(tmp_path, shared_dir) is None
    monkeypatch.setenv("AICAPTION_FONTS_DIR", str(fonts))
    assert paths.find_fonts_dir() == fonts
    monkeypatch.delenv("AICAPTION_FONTS_DIR")
    monkeypatch.setattr(paths, "_candidate_shared_dirs", lambda _directory=None: [tmp_path])
    assert paths.find_fonts_dir() is None


def test_data_dirs(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("AICAPTION_DATA_DIR", str(tmp_path))
    assert paths.default_data_dir() == tmp_path
    assert paths.models_dir() == tmp_path / "models"
    assert paths.cache_dir() == tmp_path / "cache"
    assert paths.models_dir(tmp_path / "x") == tmp_path / "x" / "models"

    monkeypatch.delenv("AICAPTION_DATA_DIR")
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    assert paths.default_data_dir() == tmp_path / paths.APP_DIR_NAME


def test_ensure_dir(tmp_path) -> None:
    created = paths.ensure_dir(tmp_path / "a" / "b")
    assert created.is_dir()
    assert paths.ensure_dir(created) == created
