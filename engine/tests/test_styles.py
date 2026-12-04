"""Style presets, validation and overrides."""

from __future__ import annotations

import pytest

from aicaption_engine.errors import StyleError
from aicaption_engine.styles import ANIMATIONS, Grouping, Style


def test_library_has_presets(library) -> None:
    assert len(library.presets) >= 10
    assert "hormozi" in library
    assert "nope" not in library
    assert set(library.ids()) == {preset.id for preset in library.presets}


def test_every_preset_is_valid_and_uses_a_bundled_font(library, fontbook) -> None:
    for preset in library.presets:
        style = preset.style.validated()
        grouping = preset.grouping.validated()
        assert style.animation in ANIMATIONS
        assert style.font in fontbook, preset.id
        assert 1 <= grouping.min_words <= grouping.max_words
        assert preset.preview_text
        assert preset.name and preset.tagline and preset.best_for
        assert preset.to_dict()["style"] == style.to_dict()


def test_resolve_style_merges_overrides(library) -> None:
    style = library.resolve_style("hormozi", {"size": 80, "animation": "karaoke"})
    base = library.get("hormozi").style
    assert style.size == 80
    assert style.animation == "karaoke"
    assert style.font == base.font  # untouched fields survive


def test_resolve_style_without_preset_uses_defaults(library) -> None:
    assert library.resolve_style().to_dict() == library.default_style.to_dict()
    assert library.resolve_grouping().to_dict() == library.default_grouping.to_dict()


def test_unknown_preset_and_field(library) -> None:
    with pytest.raises(StyleError) as info:
        library.resolve_style("does-not-exist")
    assert "hormozi" in info.value.details["available"]
    with pytest.raises(StyleError):
        library.resolve_style(None, {"colour": "#fff"})
    with pytest.raises(StyleError):
        library.resolve_grouping(None, {"maxWordz": 2})


def test_validation_clamps_and_rejects(library) -> None:
    style = library.default_style.merged({"size": 5000, "outline": -3, "x": 250}).validated()
    assert style.size == 400
    assert style.outline == 0
    assert style.x == 100
    with pytest.raises(StyleError):
        library.default_style.merged({"textColor": "red"}).validated()
    with pytest.raises(StyleError):
        library.default_style.merged({"animation": "explode"}).validated()
    with pytest.raises(StyleError):
        library.default_style.merged({"size": "big"}).validated()
    with pytest.raises(StyleError):
        library.default_style.merged({"uppercase": "yes"}).validated()
    with pytest.raises(StyleError):
        library.default_style.merged({"activeMode": "letter"}).validated()
    with pytest.raises(StyleError):
        library.default_style.merged({"anchor": "left"}).validated()


def test_animation_params_are_normalised(library) -> None:
    style = library.default_style.merged(
        {"animationParams": {"scale": 9, "duration": -5, "strength": 99}}
    ).validated()
    assert style.animation_params["scale"] == 2.0
    assert style.animation_params["duration"] == 0
    assert style.animation_params["strength"] == 40
    assert style.animation_params["radius"] == 7  # missing values use the defaults
    with pytest.raises(StyleError):
        library.default_style.merged({"animationParams": {"scale": "big"}}).validated()
    with pytest.raises(StyleError):
        library.default_style.merged({"animationParams": {"radius": "x"}}).validated()


def test_grouping_validation() -> None:
    grouping = Grouping(max_words=2, min_words=5).validated()
    assert grouping.min_words == 2
    assert Grouping(max_chars=1).validated().max_chars == 4
    with pytest.raises(StyleError):
        Grouping(mode="nope").validated()
    with pytest.raises(StyleError):
        Grouping(max_words="three").validated()
    with pytest.raises(StyleError):
        Grouping(balance=1).validated()


def test_round_trip(library) -> None:
    style = library.resolve_style("neon")
    assert Style.from_dict(style.to_dict()).to_dict() == style.to_dict()
    grouping = library.resolve_grouping("neon")
    assert Grouping.from_dict(grouping.to_dict()).to_dict() == grouping.to_dict()
