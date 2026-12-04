"""Caption style and grouping configuration.

The canonical presets live in ``shared/caption-styles.json`` and are shared by
the engine, the desktop app and the website, so a preset can never drift
between the live preview and the rendered video.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .errors import StyleError
from .paths import find_shared_dir

REFERENCE_HEIGHT = 1080
"""Style sizes are authored for a 1080-pixel-high frame and scaled to the video."""

ANIMATIONS = ("none", "pop", "bounce", "scale", "karaoke", "typewriter", "word", "glow", "fade", "slide")
ACTIVE_MODES = ("word", "phrase", "none")
ANCHORS = ("bottom", "middle", "top")
GROUPING_MODES = ("words", "phrase", "sentence")

_HEX_COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")

# JSON (camelCase, shared with the app) <-> dataclass (snake_case)
_STYLE_FIELDS: dict[str, str] = {
    "font": "font",
    "size": "size",
    "uppercase": "uppercase",
    "italic": "italic",
    "letterSpacing": "letter_spacing",
    "wordSpacing": "word_spacing",
    "lineSpacing": "line_spacing",
    "textColor": "text_color",
    "activeColor": "active_color",
    "emphasisColor": "emphasis_color",
    "outlineColor": "outline_color",
    "outline": "outline",
    "shadowColor": "shadow_color",
    "shadow": "shadow",
    "shadowOpacity": "shadow_opacity",
    "box": "box",
    "boxColor": "box_color",
    "boxOpacity": "box_opacity",
    "boxPadding": "box_padding",
    "boxActiveColor": "box_active_color",
    "boxActiveTextColor": "box_active_text_color",
    "animation": "animation",
    "animationParams": "animation_params",
    "activeMode": "active_mode",
    "emphasis": "emphasis",
    "emoji": "emoji",
    "anchor": "anchor",
    "x": "x",
    "y": "y",
    "maxWidth": "max_width",
}

_GROUPING_FIELDS: dict[str, str] = {
    "mode": "mode",
    "maxWords": "max_words",
    "maxChars": "max_chars",
    "maxLines": "max_lines",
    "maxDuration": "max_duration",
    "minWords": "min_words",
    "breakOnPunctuation": "break_on_punctuation",
    "breakOnPause": "break_on_pause",
    "balance": "balance",
}


def _camel_to_snake(name: str) -> str:
    return re.sub(r"(?<!^)(?=[A-Z])", "_", name).lower()


@dataclass
class Style:
    """Everything that controls how captions look."""

    font: str = "montserrat-black"
    size: float = 92.0
    uppercase: bool = True
    italic: bool = False
    letter_spacing: float = 0.0
    word_spacing: float = 1.0
    line_spacing: float = 1.0
    text_color: str = "#FFFFFF"
    active_color: str = "#19F0FF"
    emphasis_color: str = "#FFE600"
    outline_color: str = "#000000"
    outline: float = 7.0
    shadow_color: str = "#000000"
    shadow: float = 5.0
    shadow_opacity: float = 0.55
    box: bool = False
    box_color: str = "#000000"
    box_opacity: float = 0.8
    box_padding: float = 12.0
    box_active_color: str = "#FFE600"
    box_active_text_color: str = "#111111"
    animation: str = "pop"
    animation_params: dict[str, Any] = field(default_factory=lambda: {"scale": 1.25, "duration": 90})
    active_mode: str = "word"
    emphasis: bool = True
    emoji: bool = False
    anchor: str = "bottom"
    x: float = 50.0
    y: float = 14.0
    max_width: float = 86.0

    # -- construction ------------------------------------------------------
    @classmethod
    def from_dict(cls, data: dict[str, Any] | None, base: "Style | None" = None) -> "Style":
        style = cls(**{f: getattr(base, f) for f in _STYLE_FIELDS.values()}) if base else cls()
        if not data:
            return style
        unknown = [key for key in data if key not in _STYLE_FIELDS]
        if unknown:
            raise StyleError(f"Unknown style field(s): {', '.join(sorted(unknown))}")
        for key, attr in _STYLE_FIELDS.items():
            if key in data and data[key] is not None:
                setattr(style, attr, data[key])
        return style

    def to_dict(self) -> dict[str, Any]:
        return {key: getattr(self, attr) for key, attr in _STYLE_FIELDS.items()}

    def merged(self, overrides: dict[str, Any] | None) -> "Style":
        return Style.from_dict(overrides, base=self)

    # -- validation --------------------------------------------------------
    def validated(self) -> "Style":
        """Return a copy with every value clamped to a safe range."""

        def number(name: str, value: Any, low: float, high: float) -> float:
            try:
                result = float(value)
            except (TypeError, ValueError) as exc:
                raise StyleError(f"Style field '{name}' must be a number, got {value!r}") from exc
            if result != result:  # NaN
                raise StyleError(f"Style field '{name}' must be a number")
            return max(low, min(high, result))

        def color(name: str, value: Any) -> str:
            if not isinstance(value, str) or not _HEX_COLOR.match(value):
                raise StyleError(f"Style field '{name}' must be a #RRGGBB colour, got {value!r}")
            return value.upper()

        def boolean(name: str, value: Any) -> bool:
            if not isinstance(value, bool):
                raise StyleError(f"Style field '{name}' must be true or false, got {value!r}")
            return value

        def enum(name: str, value: Any, allowed: tuple[str, ...]) -> str:
            if value not in allowed:
                raise StyleError(f"Style field '{name}' must be one of {', '.join(allowed)}, got {value!r}")
            return value

        params = dict(self.animation_params or {})
        scale = number("animationParams.scale", params.get("scale", 1.25), 1.0, 2.0)
        duration = number("animationParams.duration", params.get("duration", 90), 0, 2000)
        radius = number("animationParams.radius", params.get("radius", 7), 0, 40)
        strength = number("animationParams.strength", params.get("strength", 10), 0, 40)
        distance = number("animationParams.distance", params.get("distance", 40), 0, 400)

        return Style(
            font=str(self.font),
            size=number("size", self.size, 12, 400),
            uppercase=boolean("uppercase", self.uppercase),
            italic=boolean("italic", self.italic),
            letter_spacing=number("letterSpacing", self.letter_spacing, -20, 60),
            word_spacing=number("wordSpacing", self.word_spacing, 0, 4),
            line_spacing=number("lineSpacing", self.line_spacing, 0.5, 3),
            text_color=color("textColor", self.text_color),
            active_color=color("activeColor", self.active_color),
            emphasis_color=color("emphasisColor", self.emphasis_color),
            outline_color=color("outlineColor", self.outline_color),
            outline=number("outline", self.outline, 0, 40),
            shadow_color=color("shadowColor", self.shadow_color),
            shadow=number("shadow", self.shadow, 0, 40),
            shadow_opacity=number("shadowOpacity", self.shadow_opacity, 0, 1),
            box=boolean("box", self.box),
            box_color=color("boxColor", self.box_color),
            box_opacity=number("boxOpacity", self.box_opacity, 0, 1),
            box_padding=number("boxPadding", self.box_padding, 0, 80),
            box_active_color=color("boxActiveColor", self.box_active_color),
            box_active_text_color=color("boxActiveTextColor", self.box_active_text_color),
            animation=enum("animation", self.animation, ANIMATIONS),
            animation_params={
                "scale": scale,
                "duration": duration,
                "radius": radius,
                "strength": strength,
                "distance": distance,
            },
            active_mode=enum("activeMode", self.active_mode, ACTIVE_MODES),
            emphasis=boolean("emphasis", self.emphasis),
            emoji=boolean("emoji", self.emoji),
            anchor=enum("anchor", self.anchor, ANCHORS),
            x=number("x", self.x, 0, 100),
            y=number("y", self.y, 0, 100),
            max_width=number("maxWidth", self.max_width, 20, 100),
        )


@dataclass
class Grouping:
    """How words are grouped into caption cues and lines."""

    mode: str = "phrase"
    max_words: int = 3
    max_chars: int = 22
    max_lines: int = 1
    max_duration: float = 3.5
    min_words: int = 1
    break_on_punctuation: bool = True
    break_on_pause: float = 0.6
    balance: bool = True

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None, base: "Grouping | None" = None) -> "Grouping":
        grouping = cls(**{f: getattr(base, f) for f in _GROUPING_FIELDS.values()}) if base else cls()
        if not data:
            return grouping
        unknown = [key for key in data if key not in _GROUPING_FIELDS]
        if unknown:
            raise StyleError(f"Unknown grouping field(s): {', '.join(sorted(unknown))}")
        for key, attr in _GROUPING_FIELDS.items():
            if key in data and data[key] is not None:
                setattr(grouping, attr, data[key])
        return grouping

    def to_dict(self) -> dict[str, Any]:
        return {key: getattr(self, attr) for key, attr in _GROUPING_FIELDS.items()}

    def validated(self) -> "Grouping":
        def integer(name: str, value: Any, low: int, high: int) -> int:
            try:
                result = int(value)
            except (TypeError, ValueError) as exc:
                raise StyleError(f"Grouping field '{name}' must be an integer, got {value!r}") from exc
            return max(low, min(high, result))

        def number(name: str, value: Any, low: float, high: float) -> float:
            try:
                result = float(value)
            except (TypeError, ValueError) as exc:
                raise StyleError(f"Grouping field '{name}' must be a number, got {value!r}") from exc
            return max(low, min(high, result))

        def boolean(name: str, value: Any) -> bool:
            if not isinstance(value, bool):
                raise StyleError(f"Grouping field '{name}' must be true or false, got {value!r}")
            return value

        if self.mode not in GROUPING_MODES:
            raise StyleError(f"Grouping field 'mode' must be one of {', '.join(GROUPING_MODES)}, got {self.mode!r}")

        max_words = integer("maxWords", self.max_words, 1, 40)
        return Grouping(
            mode=self.mode,
            max_words=max_words,
            max_chars=integer("maxChars", self.max_chars, 4, 120),
            max_lines=integer("maxLines", self.max_lines, 1, 3),
            max_duration=number("maxDuration", self.max_duration, 0.2, 30),
            min_words=integer("minWords", self.min_words, 1, max_words),
            break_on_punctuation=boolean("breakOnPunctuation", self.break_on_punctuation),
            break_on_pause=number("breakOnPause", self.break_on_pause, 0, 10),
            balance=boolean("balance", self.balance),
        )


@dataclass
class Preset:
    """A named style plus its recommended grouping."""

    id: str
    name: str
    tagline: str
    best_for: str
    preview_text: str
    style: Style
    grouping: Grouping

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "tagline": self.tagline,
            "bestFor": self.best_for,
            "previewText": self.preview_text,
            "style": self.style.to_dict(),
            "grouping": self.grouping.to_dict(),
        }


class StyleLibrary:
    """Defaults and presets loaded from ``shared/caption-styles.json``."""

    def __init__(self, default_style: Style, default_grouping: Grouping, presets: list[Preset]) -> None:
        self.default_style = default_style
        self.default_grouping = default_grouping
        self.presets = presets
        self._by_id = {preset.id: preset for preset in presets}

    def get(self, preset_id: str) -> Preset:
        try:
            return self._by_id[preset_id]
        except KeyError as exc:
            raise StyleError(
                f"Unknown caption style '{preset_id}'",
                details={"available": sorted(self._by_id)},
            ) from exc

    def __contains__(self, preset_id: object) -> bool:
        return preset_id in self._by_id

    def ids(self) -> list[str]:
        return [preset.id for preset in self.presets]

    def resolve_style(self, preset_id: str | None = None, overrides: dict[str, Any] | None = None) -> Style:
        base = self.get(preset_id).style if preset_id else self.default_style
        return base.merged(overrides).validated()

    def resolve_grouping(self, preset_id: str | None = None, overrides: dict[str, Any] | None = None) -> Grouping:
        base = self.get(preset_id).grouping if preset_id else self.default_grouping
        return Grouping.from_dict(overrides, base=base).validated()


def load_style_library(shared_dir: str | Path | None = None) -> StyleLibrary:
    directory = find_shared_dir(shared_dir)
    if directory is None:
        raise StyleError("shared/caption-styles.json was not found. Pass --shared-dir.")
    try:
        data = json.loads((directory / "caption-styles.json").read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:  # pragma: no cover - corrupt install
        raise StyleError(f"caption-styles.json is not valid JSON: {exc}") from exc

    defaults = data.get("defaults", {})
    default_style = Style.from_dict(defaults.get("style")).validated()
    default_grouping = Grouping.from_dict(defaults.get("grouping")).validated()

    presets: list[Preset] = []
    for entry in data.get("styles", []):
        style = default_style.merged(entry.get("style")).validated()
        grouping = Grouping.from_dict(entry.get("grouping"), base=default_grouping).validated()
        presets.append(
            Preset(
                id=entry["id"],
                name=entry.get("name", entry["id"].title()),
                tagline=entry.get("tagline", ""),
                best_for=entry.get("bestFor", ""),
                preview_text=entry.get("previewText", "CAPTION PREVIEW"),
                style=style,
                grouping=grouping,
            )
        )
    if not presets:
        raise StyleError("caption-styles.json does not define any styles")
    return StyleLibrary(default_style, default_grouping, presets)
