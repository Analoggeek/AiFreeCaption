"""Bundled font pack: metadata, script coverage and HarfBuzz text metrics."""

from __future__ import annotations

import json

import pytest

from aicaption_engine.errors import FontError
from aicaption_engine.fonts import (
    FontBook,
    Shaper,
    base_language,
    is_rtl_script,
    load_fontbook,
    script_for_language,
    script_uses_spaces,
    system_font_for,
)


def test_language_helpers() -> None:
    assert base_language("en-US") == "en"
    assert base_language("EN") == "en"
    assert base_language("hi_IN") == "hi"
    assert base_language(None) == "en"
    assert script_for_language("hi") == "devanagari"
    assert script_for_language("ru") == "cyrillic"
    assert script_for_language("xx") == "latin"
    assert is_rtl_script("arabic") and is_rtl_script("hebrew")
    assert not is_rtl_script("latin")
    assert script_uses_spaces("latin") and script_uses_spaces("devanagari")
    assert not script_uses_spaces("cjk") and not script_uses_spaces("thai")
    assert system_font_for("ja", "cjk", "win32") == "Yu Gothic UI"
    assert system_font_for("ja", "cjk", "linux") == "Noto Sans CJK JP"
    assert system_font_for("zh", "cjk", "darwin") == "PingFang SC"
    assert system_font_for("ko", "cjk", "linux") == "Noto Sans CJK KR"
    assert system_font_for("en", "latin", "linux") is None


def test_fontbook(fontbook) -> None:
    assert len(fontbook) >= 30
    assert "montserrat-black" in fontbook
    assert "nope" not in fontbook
    assert fontbook.missing_files() == []
    font = fontbook.get("montserrat-black")
    assert font.family == "Montserrat Black"
    assert font.path.is_file()
    assert fontbook.by_family("montserrat black") is font
    assert fontbook.by_family("nope") is None
    emoji = fontbook.emoji()
    assert emoji is not None and emoji.is_emoji and emoji.id == "noto-color-emoji"
    with pytest.raises(FontError):
        fontbook.get("nope")
    data = font.to_dict()
    assert data["id"] == "montserrat-black"
    assert data["scripts"] == sorted(font.scripts)
    assert data["isEmoji"] is False


def test_for_script(fontbook) -> None:
    assert fontbook.for_script("latin", "anton").id == "anton"
    assert fontbook.for_script("devanagari", "anton").id == "poppins-black"
    assert fontbook.for_script("arabic", "anton").id == "tajawal-black"
    assert fontbook.for_script("thai", "anton").id == "kanit-black"
    assert fontbook.for_script("hebrew", "anton").id == "assistant-extra-bold"
    assert fontbook.for_script("cyrillic", "anton").id == "montserrat-black"
    assert fontbook.for_script("greek", "anton").id == "inter-extra-bold"
    # No bundled font covers CJK: the preferred font is kept for its metrics
    # and libass is asked for a system font instead.
    assert fontbook.for_script("cjk", "anton").id == "anton"
    # The emoji face is never used for text.
    assert fontbook.for_script("latin", "noto-color-emoji").id == "montserrat-black"
    assert fontbook.for_script("latin").id == "montserrat-black"


def test_shaper(fontbook) -> None:
    shaper = Shaper(fontbook.get("montserrat-black"))
    assert shaper.exact
    assert shaper.width("", 100) == 0.0
    assert shaper.width("H", 100) > 0
    assert shaper.width("HH", 100) == pytest.approx(2 * shaper.width("H", 100), rel=0.02)
    assert shaper.width("H", 200) == pytest.approx(2 * shaper.width("H", 100))
    assert shaper.width("H", 100, 5) == pytest.approx(shaper.width("H", 100) + 5)
    assert shaper.glyph_count("HH") == 2
    assert shaper.glyph_count("") == 0
    assert shaper.space_width(100) > 0
    assert shaper.space_width(200) == pytest.approx(2 * shaper.space_width(100))
    ascent, descent = shaper.ink_extents("H")
    assert 0.5 < ascent < 1.2
    assert 0.0 <= descent < 0.6
    assert shaper.ink_extents("") == (0.0, 0.0)
    left, right = shaper.ink_box("H")
    assert left <= 0.15
    assert right >= shaper.width("H", 1.0) * 0.8
    assert shaper.ink_box("") == (0.0, 0.0)


def test_shaper_other_scripts(fontbook) -> None:
    devanagari = Shaper(fontbook.get("poppins-black"))
    assert devanagari.width("नमस्ते", 100) > 0
    assert devanagari.glyph_count("क्ष") <= 4
    arabic = Shaper(fontbook.get("tajawal-black"))
    assert arabic.width("مرحبا", 100) > 0
    ascent, descent = arabic.ink_extents("مرحبا")
    assert ascent > 0.2


def test_ass_size_round_trip(fontbook) -> None:
    for font in fontbook:
        if font.is_emoji:
            continue
        assert font.ass_size_ratio > 1.0
        assert font.em_from_ass_size(font.ass_size(100)) == pytest.approx(100)
        assert font.win_ascent > 0 and font.win_descent >= 0
        ascent, descent = font.ink_for("latin")
        assert ascent > 0.3
        assert 0.0 <= descent < ascent


def test_fontbook_errors(tmp_path) -> None:
    with pytest.raises(FontError):
        FontBook(tmp_path)
    with pytest.raises(FontError):
        load_fontbook(tmp_path)
    with pytest.raises(FontError):
        FontBook(tmp_path / "missing")


def test_manifest_matches_files(shared_dir) -> None:
    data = json.loads((shared_dir / "fonts" / "fonts.json").read_text(encoding="utf-8"))
    files = {path.name for path in (shared_dir / "fonts").glob("*.ttf")}
    assert {entry["file"] for entry in data["fonts"]} == files
    for entry in data["fonts"]:
        assert entry["family"] and entry["fullName"] and entry["postScriptName"]
        assert entry["bytes"] == (shared_dir / "fonts" / entry["file"]).stat().st_size
        assert entry["unitsPerEm"] > 0
