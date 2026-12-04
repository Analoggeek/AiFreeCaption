"""Bundled font pack: metadata, script coverage and HarfBuzz text metrics.

Why this module exists
----------------------
Most caption tools ask libass for "Montserrat" or "Anton" and hope the font is
installed.  When it is not, libass silently substitutes a default face and the
burned-in video looks nothing like the preview.  AI Caption Pro ships its own
font pack and passes it to libass with ``fontsdir``, so the render always uses
the exact typeface shown in the live preview - offline, on every machine.

Sizing
------
libass mimics GDI and treats the ASS font size as ``usWinAscent + usWinDescent``
(not the em size).  ``assSizeRatio`` in ``fonts.json`` stores that ratio, so a
CSS-style em size converts to an ASS size with ``em * assSizeRatio``.  This was
verified by rendering every bundled font and measuring the resulting pixels.
"""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Iterable

from .errors import FontError

# ---------------------------------------------------------------------------
# Language -> script
# ---------------------------------------------------------------------------

_LATIN = (
    "en es fr de pt it nl pl ro sv no da fi cs sk hu hr sl et lv lt id ms vi tl sw tr az uz ca eu gl af sq "
    "is ga cy br oc co la eo jv su cebilo tlh"
).split()
_CYRILLIC = "ru uk bg sr mk be kk ky mn tg".split()
_CJK = "zh ja ko yue wuu".split()
_ARABIC = "ar ur fa ps ug sd".split()
_DEVANAGARI = "hi mr ne sa awa bho mai kok".split()
_THAI = "th".split()
_HEBREW = "he yi".split()
_GREEK = "el".split()

LANGUAGE_SCRIPTS: dict[str, str] = {}
for _code in _LATIN:
    LANGUAGE_SCRIPTS[_code] = "latin"
for _code in _CYRILLIC:
    LANGUAGE_SCRIPTS[_code] = "cyrillic"
for _code in _CJK:
    LANGUAGE_SCRIPTS[_code] = "cjk"
for _code in _ARABIC:
    LANGUAGE_SCRIPTS[_code] = "arabic"
for _code in _DEVANAGARI:
    LANGUAGE_SCRIPTS[_code] = "devanagari"
for _code in _THAI:
    LANGUAGE_SCRIPTS[_code] = "thai"
for _code in _HEBREW:
    LANGUAGE_SCRIPTS[_code] = "hebrew"
for _code in _GREEK:
    LANGUAGE_SCRIPTS[_code] = "greek"

RTL_SCRIPTS = frozenset({"arabic", "hebrew"})
NO_SPACE_SCRIPTS = frozenset({"cjk", "thai"})

# Bundled fonts that cover a script, best first.  Used when the style's own
# font does not contain the script of the spoken language.
SCRIPT_FALLBACKS: dict[str, tuple[str, ...]] = {
    "latin": ("montserrat-black", "poppins-black", "inter-extra-bold", "anton"),
    "cyrillic": ("montserrat-black", "inter-extra-bold", "oswald-bold", "russo-one"),
    "greek": ("inter-extra-bold", "inter-medium"),
    "devanagari": ("poppins-black", "poppins-extra-bold", "baloo-2-extra-bold", "poppins-bold"),
    "arabic": ("tajawal-black", "tajawal-extra-bold"),
    "hebrew": ("assistant-extra-bold", "secular-one", "fredoka-bold"),
    "thai": ("kanit-black", "kanit-bold"),
}

# Scripts we cannot bundle (CJK fonts are 15 MB+ and always installed with the
# OS).  libass resolves these names through fontconfig and falls back to any
# installed font that covers the script if the preferred one is missing.
SYSTEM_FONTS: dict[str, dict[str, dict[str, str]]] = {
    "cjk": {
        "zh": {"win32": "Microsoft YaHei UI", "darwin": "PingFang SC", "linux": "Noto Sans CJK SC"},
        "ja": {"win32": "Yu Gothic UI", "darwin": "Hiragino Sans", "linux": "Noto Sans CJK JP"},
        "ko": {"win32": "Malgun Gothic", "darwin": "Apple SD Gothic Neo", "linux": "Noto Sans CJK KR"},
    },
    "greek": {"el": {"win32": "Segoe UI", "darwin": "Helvetica Neue", "linux": "DejaVu Sans"}},
    "arabic": {"ar": {"win32": "Segoe UI", "darwin": "Geeza Pro", "linux": "Noto Sans Arabic"}},
    "hebrew": {"he": {"win32": "Segoe UI", "darwin": "Arial Hebrew", "linux": "Noto Sans Hebrew"}},
    "thai": {"th": {"win32": "Leelawadee UI", "darwin": "Thonburi", "linux": "Noto Sans Thai"}},
    "devanagari": {"hi": {"win32": "Nirmala UI", "darwin": "Kohinoor Devanagari", "linux": "Noto Sans Devanagari"}},
}


def base_language(language: str | None) -> str:
    """``"en-US"`` / ``"EN"`` -> ``"en"``."""
    if not language:
        return "en"
    return language.strip().lower().replace("_", "-").split("-", 1)[0]


def script_for_language(language: str | None) -> str:
    return LANGUAGE_SCRIPTS.get(base_language(language), "latin")


def is_rtl_script(script: str) -> bool:
    return script in RTL_SCRIPTS


def script_uses_spaces(script: str) -> bool:
    return script not in NO_SPACE_SCRIPTS


def system_font_for(language: str | None, script: str, platform: str | None = None) -> str | None:
    """Name of an operating-system font that covers *script*."""
    platform = platform or sys.platform
    key = "win32" if platform.startswith("win") else "darwin" if platform == "darwin" else "linux"
    by_language = SYSTEM_FONTS.get(script)
    if not by_language:
        return None
    entry = by_language.get(base_language(language)) or next(iter(by_language.values()))
    return entry.get(key)


# ---------------------------------------------------------------------------
# Font metadata
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class FontInfo:
    """One font file from the bundled pack."""

    id: str
    family: str
    file: str
    path: Path
    weight: int
    italic: bool
    scripts: frozenset[str]
    ass_size_ratio: float
    win_ascent: float
    win_descent: float
    cap_height: float
    x_height: float
    space_width: float
    upper_avg_width: float
    mixed_avg_width: float
    ink: tuple[tuple[str, float, float], ...] = ()
    is_emoji: bool = False

    def ink_for(self, script: str = "latin") -> tuple[float, float]:
        """Typical (ascent, descent) of caption text in *script*, in em."""
        for name, ascent, descent in self.ink:
            if name == script:
                return ascent, descent
        for name, ascent, descent in self.ink:
            if name == "latin":
                return ascent, descent
        if self.ink:
            return self.ink[0][1], self.ink[0][2]
        return self.cap_height, round(self.cap_height * 0.28, 4)

    @property
    def ascent(self) -> float:
        """Typical ink height above the baseline (em fraction)."""
        return self.ink_for("latin")[0]

    @property
    def descent(self) -> float:
        """Typical ink depth below the baseline (em fraction)."""
        return self.ink_for("latin")[1]

    def ass_size(self, em: float) -> float:
        """ASS/libass font size that renders this font at *em* pixels."""
        return em * self.ass_size_ratio

    def em_from_ass_size(self, size: float) -> float:
        return size / self.ass_size_ratio if self.ass_size_ratio else size

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "family": self.family,
            "file": self.file,
            "weight": self.weight,
            "italic": self.italic,
            "scripts": sorted(self.scripts),
            "isEmoji": self.is_emoji,
            "assSizeRatio": self.ass_size_ratio,
            "winAscent": self.win_ascent,
            "winDescent": self.win_descent,
            "capHeight": self.cap_height,
            "xHeight": self.x_height,
            "ink": {name: [ascent, descent] for name, ascent, descent in self.ink},
            "spaceWidth": self.space_width,
        }


class FontBook:
    """The bundled fonts, indexed by id and by family name."""

    def __init__(self, fonts_dir: str | Path) -> None:
        self.fonts_dir = Path(fonts_dir)
        manifest = self.fonts_dir / "fonts.json"
        if not manifest.is_file():
            raise FontError(f"Font pack manifest not found: {manifest}")
        try:
            data = json.loads(manifest.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:  # pragma: no cover - corrupt install
            raise FontError(f"Font pack manifest is not valid JSON: {exc}") from exc

        fonts: dict[str, FontInfo] = {}
        for entry in data.get("fonts", []):
            path = self.fonts_dir / entry["file"]
            info = FontInfo(
                id=entry["id"],
                family=entry["family"],
                file=entry["file"],
                path=path,
                weight=int(entry.get("weight", 400)),
                italic=bool(entry.get("italic", False)),
                scripts=frozenset(entry.get("scripts", ())),
                ass_size_ratio=float(entry["assSizeRatio"]),
                win_ascent=float(entry["winAscent"]),
                win_descent=float(entry["winDescent"]),
                cap_height=float(entry.get("capHeight", 0.7)),
                x_height=float(entry.get("xHeight", 0.5)),
                space_width=float(entry.get("spaceWidth", 0.25)),
                upper_avg_width=float(entry.get("upperAvgWidth", 0.65)),
                mixed_avg_width=float(entry.get("mixedAvgWidth", 0.55)),
                ink=tuple(
                    (str(name), float(values[0]), float(values[1]))
                    for name, values in (entry.get("ink") or {}).items()
                ),
                is_emoji="emoji" in entry.get("scripts", ()),
            )
            fonts[info.id] = info
        if not fonts:
            raise FontError(f"Font pack manifest contains no fonts: {manifest}")
        self._fonts = fonts
        self._by_family = {f.family.lower(): f for f in fonts.values()}

    # -- lookup ------------------------------------------------------------
    def __contains__(self, font_id: object) -> bool:
        return font_id in self._fonts

    def __iter__(self) -> Iterable[FontInfo]:
        return iter(self._fonts.values())

    def __len__(self) -> int:
        return len(self._fonts)

    def all(self) -> list[FontInfo]:
        return list(self._fonts.values())

    def get(self, font_id: str) -> FontInfo:
        try:
            return self._fonts[font_id]
        except KeyError as exc:
            raise FontError(f"Unknown font id '{font_id}'", details={"available": sorted(self._fonts)}) from exc

    def by_family(self, family: str) -> FontInfo | None:
        return self._by_family.get(family.strip().lower())

    def emoji(self) -> FontInfo | None:
        for font in self._fonts.values():
            if font.is_emoji:
                return font
        return None

    def missing_files(self) -> list[str]:
        return [f.file for f in self._fonts.values() if not f.path.is_file()]

    # -- selection ---------------------------------------------------------
    def for_script(self, script: str, preferred: str | None = None) -> FontInfo:
        """Pick the best bundled font for *script*.

        The style's preferred font wins whenever it covers the script; otherwise
        the first bundled font that does is used.  If nothing covers the script
        (CJK and other system-only scripts) the preferred font is returned and
        :func:`system_font_for` provides the family name libass should use.
        """
        if preferred and preferred in self._fonts:
            font = self._fonts[preferred]
            # The emoji face is never a caption font, even though it is the
            # preferred one in a request.
            if not font.is_emoji and (script in font.scripts or script == "latin"):
                return font
        for font_id in SCRIPT_FALLBACKS.get(script, ()):
            if font_id in self._fonts:
                return self._fonts[font_id]
        for font in self._fonts.values():
            if script in font.scripts and not font.is_emoji:
                return font
        return self._fonts[preferred] if preferred in self._fonts else next(iter(self._fonts.values()))


# ---------------------------------------------------------------------------
# Text metrics
# ---------------------------------------------------------------------------


class Shaper:
    """Measures text with HarfBuzz - the same shaper libass uses.

    The engine positions every word explicitly, so the advance widths it
    computes must match libass exactly.  HarfBuzz guarantees that; if the
    ``uharfbuzz`` module is unavailable the shaper falls back to average
    character widths, which keeps the engine usable (with slightly looser
    spacing) instead of failing.
    """

    def __init__(self, font: FontInfo) -> None:
        self.font = font
        self._hb = None
        self._hb_font = None
        self._upem = 1000
        try:  # pragma: no cover - depends on the environment
            import uharfbuzz as hb

            blob = hb.Blob.from_file_path(str(font.path))
            face = hb.Face(blob)
            self._hb = hb
            self._hb_font = hb.Font(face)
            self._upem = face.upem
        except Exception:  # pragma: no cover - optional dependency / unreadable font
            self._hb = None

    @property
    def exact(self) -> bool:
        return self._hb is not None

    @lru_cache(maxsize=4096)
    def _shape(self, text: str) -> tuple[tuple[int, ...], tuple[int, ...]]:
        """Return (advances, cluster counts) in font units."""
        assert self._hb is not None
        buf = self._hb.Buffer()
        buf.add_str(text)
        buf.guess_segment_properties()
        self._hb.shape(self._hb_font, buf, {})
        advances = tuple(int(p.x_advance) for p in buf.glyph_positions)
        clusters = tuple(int(i.cluster) for i in buf.glyph_infos)
        return advances, clusters

    @lru_cache(maxsize=4096)
    def ink_extents(self, text: str) -> tuple[float, float]:
        """(ascent, descent) of the ink of *text*, in em fractions."""
        if not text:
            return 0.0, 0.0
        if self._hb is None:
            return self.font.ink_for()
        buf = self._hb.Buffer()
        buf.add_str(text)
        buf.guess_segment_properties()
        self._hb.shape(self._hb_font, buf, {})
        ascent = 0.0
        descent = 0.0
        for info, pos in zip(buf.glyph_infos, buf.glyph_positions):
            extents = self._hb_font.get_glyph_extents(info.codepoint)
            if extents is None:
                continue
            top = pos.y_offset + extents.y_bearing
            bottom = top + extents.height
            ascent = max(ascent, top)
            descent = max(descent, -bottom)
        return ascent / self._upem, descent / self._upem

    @lru_cache(maxsize=4096)
    def ink_box(self, text: str) -> tuple[float, float]:
        """Horizontal ink extents of *text* in em: ``(left, right)``.

        Measured from the pen origin, so ``right`` can exceed the advance
        width when a glyph overhangs (common in display fonts) - the layout
        uses it to keep neighbouring words from colliding when one scales.
        """
        if not text:
            return 0.0, 0.0
        if self._hb is None:
            return 0.0, len(text) * (self.font.upper_avg_width if text.isupper() else self.font.mixed_avg_width)
        buf = self._hb.Buffer()
        buf.add_str(text)
        buf.guess_segment_properties()
        self._hb.shape(self._hb_font, buf, {})
        pen = 0
        left: float | None = None
        right: float | None = None
        for info, pos in zip(buf.glyph_infos, buf.glyph_positions):
            extents = self._hb_font.get_glyph_extents(info.codepoint)
            if extents is not None and extents.width:
                x0 = pen + pos.x_offset + extents.x_bearing
                x1 = x0 + extents.width
                left = x0 if left is None else min(left, x0)
                right = x1 if right is None else max(right, x1)
            pen += pos.x_advance
        if left is None or right is None:
            return 0.0, pen / self._upem
        return left / self._upem, right / self._upem

    def width(self, text: str, em: float, letter_spacing: float = 0.0) -> float:
        """Advance width of *text* in pixels when set at *em* pixels."""
        if not text:
            return 0.0
        if self._hb is not None:
            advances, _ = self._shape(text)
            return sum(advances) / self._upem * em + letter_spacing * len(advances)
        per_char = self.font.upper_avg_width if text.isupper() else self.font.mixed_avg_width
        return len(text) * per_char * em + letter_spacing * len(text)

    def glyph_count(self, text: str) -> int:
        if not text:
            return 0
        if self._hb is not None:
            advances, _ = self._shape(text)
            return len(advances)
        return len(text)

    def space_width(self, em: float) -> float:
        if self._hb is not None:
            advances, _ = self._shape(" ")
            if advances:
                return advances[0] / self._upem * em
        return self.font.space_width * em


def load_fontbook(fonts_dir: str | Path | None = None) -> FontBook:
    from .paths import find_fonts_dir

    resolved = find_fonts_dir(fonts_dir)
    if resolved is None:
        raise FontError(
            "Bundled font pack not found. Pass --fonts-dir or set AICAPTION_FONTS_DIR."
        )
    book = FontBook(resolved)
    missing = book.missing_files()
    if missing:
        raise FontError(
            f"{len(missing)} bundled font file(s) are missing from {resolved}",
            details={"missing": missing[:10]},
        )
    return book
