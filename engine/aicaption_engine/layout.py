"""Pixel-accurate caption layout.

Every word gets an explicit position, so the engine can animate a single word
(pop, bounce, karaoke fill, ...) without disturbing its neighbours - something
libass cannot do on its own, because ``\\fscx``/``\\fscy`` scale the whole line
box and shift everything that follows.

The same rules are mirrored in ``desktop/src/lib/captions/layout.ts`` for the
live preview, so what the user sees while editing is what gets rendered.

Verified libass behaviour this module relies on (see tests/test_ass.py):

* em size in pixels = ASS font size / ``assSizeRatio``;
* with ``\\an2\\pos(x, y)`` the line-box bottom sits at *y* and the baseline at
  ``y - winDescent * em``; scaling by *s* keeps the line-box bottom at *y*, so
  the baseline moves to ``y - winDescent * em * s`` and must be compensated
  with ``\\move``;
* the horizontal centre of a line stays at *x* while it scales.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .fonts import (
    FontBook,
    FontInfo,
    Shaper,
    is_rtl_script,
    script_for_language,
    script_uses_spaces,
    system_font_for,
)
from .styles import REFERENCE_HEIGHT, Style

LINE_GAP = 0.26  # em of clear space between the ink of two lines at lineSpacing 1
EMOJI_ADVANCE = 1.25  # em reserved after a word for its emoji
EMOJI_EM = 1.0  # em size of the emoji sprite relative to the caption em
EMOJI_BITMAP = (1.248, 1.174)  # CBDT strike 136x128 at 109 px per em
EMOJI_GAP = 0.12  # em between a word and its emoji
EMOJI_TOP = 0.93  # fraction of the emoji bitmap that sits above the baseline
MIN_SHRINK = 0.55  # never shrink a cue below this fraction of the style size
GAP_FILL = 0.3  # s - bridge gaps shorter than this between consecutive cues
MIN_CUE_DURATION = 0.35  # s
COLOR_FADE = 0.06  # s - colour transitions are quick but not instant
HOLD_AFTER_POP = 0.04  # s


@dataclass
class WordLayout:
    index: int
    text: str
    raw: str
    line: int
    cx: float
    baseline: float
    width: float
    start: float
    end: float
    active_end: float
    emphasis: bool
    ascent: float = 0.0  # ink height above the baseline (px)
    descent: float = 0.0  # ink depth below the baseline (px)
    ink_left: float = 0.0  # ink edge left of the centre (px, <= 0)
    ink_right: float = 0.0  # ink edge right of the centre (px, >= 0)
    rtl: bool = False
    emoji: str | None = None
    emoji_left: float | None = None
    emoji_top: float | None = None
    emoji_size: float = 0.0

    @property
    def centre_y(self) -> float:
        """Vertical centre of the ink - the fixed point of a scale animation."""
        return self.baseline - (self.ascent - self.descent) / 2.0

    @property
    def extent_left(self) -> float:
        """How far the word (and its emoji) reaches left of its centre."""
        reach = max(self.width / 2.0, -self.ink_left)
        if self.emoji and self.rtl:
            reach = max(reach, self.width / 2.0 + (EMOJI_ADVANCE + EMOJI_GAP) / EMOJI_EM * self.emoji_size)
        return reach

    @property
    def extent_right(self) -> float:
        """How far the word (and its emoji) reaches right of its centre."""
        reach = max(self.width / 2.0, self.ink_right)
        if self.emoji and not self.rtl:
            reach = max(reach, self.width / 2.0 + (EMOJI_ADVANCE + EMOJI_GAP) / EMOJI_EM * self.emoji_size)
        return reach


@dataclass
class CueLayout:
    index: int
    start: float  # when the cue appears
    end: float  # when the cue disappears
    words: list[WordLayout]
    em: float
    ink_ascent: float
    ink_descent: float
    lines: list[str] = field(default_factory=list)

    @property
    def line_count(self) -> int:
        return max((word.line for word in self.words), default=0) + 1


@dataclass
class Layout:
    width: int
    height: int
    scale: float
    style: Style
    font: FontInfo
    family: str
    script: str
    rtl: bool
    em: float
    cues: list[CueLayout]
    native: bool = False
    """True when libass must lay the text out itself (system-font scripts)."""

    def to_dict(self) -> dict[str, Any]:
        return {
            "width": self.width,
            "height": self.height,
            "scale": round(self.scale, 4),
            "font": self.font.id,
            "family": self.family,
            "script": self.script,
            "rtl": self.rtl,
            "em": round(self.em, 2),
            "native": self.native,
            "cues": [
                {
                    "index": cue.index,
                    "start": round(cue.start, 3),
                    "end": round(cue.end, 3),
                    "em": round(cue.em, 2),
                    "lines": cue.lines,
                    "words": [
                        {
                            "text": word.text,
                            "cx": round(word.cx, 2),
                            "baseline": round(word.baseline, 2),
                            "ascent": round(word.ascent, 2),
                            "descent": round(word.descent, 2),
                            "width": round(word.width, 2),
                            "start": round(word.start, 3),
                            "end": round(word.end, 3),
                            "emphasis": word.emphasis,
                            "emoji": word.emoji,
                        }
                        for word in cue.words
                    ],
                }
                for cue in self.cues
            ],
        }


def display_text(text: str, style: Style, script: str) -> str:
    value = text.strip()
    if style.uppercase and script in ("latin", "cyrillic", "greek"):
        return value.upper()
    return value


def cue_windows(cues: list[dict[str, Any]], duration: float | None = None) -> list[tuple[float, float]]:
    """Display window of every cue: gaps are bridged so captions do not flicker."""
    windows: list[tuple[float, float]] = []
    count = len(cues)
    for index, cue in enumerate(cues):
        start = float(cue["start"])
        end = float(cue["end"])
        if index + 1 < count:
            next_start = float(cues[index + 1]["start"])
            if next_start - end < GAP_FILL:
                end = next_start
            elif end - start < MIN_CUE_DURATION:
                end = min(start + MIN_CUE_DURATION, next_start - 0.04)
        else:
            end = max(end, start + MIN_CUE_DURATION)
            if duration:
                end = min(end + 0.2, max(duration, end))
        windows.append((start, max(end, start + 0.05)))
    return windows


def layout_cues(
    cues: dict[str, Any] | list[dict[str, Any]],
    style: Style,
    fontbook: FontBook,
    width: int,
    height: int,
    *,
    language: str | None = None,
    duration: float | None = None,
) -> Layout:
    """Lay every cue out for a *width* x *height* frame."""
    cue_list = cues["cues"] if isinstance(cues, dict) else list(cues)
    if isinstance(cues, dict) and not language:
        language = cues.get("language")
    script = script_for_language(language)
    font = fontbook.for_script(script, style.font)
    native = script not in font.scripts
    family = font.family
    if native:
        family = system_font_for(language, script) or font.family

    # Sizes are authored for a 1080-pixel-high frame.  A portrait or square
    # video is scaled by its short side instead, otherwise a caption sized for
    # the height of a phone video would be far too wide for it.
    scale = min(width, height) / REFERENCE_HEIGHT
    base_em = style.size * scale
    letter_spacing = style.letter_spacing * scale
    outline = (0.0 if style.box else style.outline) * scale
    shadow = (0.0 if style.box else style.shadow) * scale
    shaper = Shaper(font)
    rtl = is_rtl_script(script)
    spaced = script_uses_spaces(script)
    anchor_ink = font.ink_for(script)
    max_width = max(120.0, style.max_width / 100.0 * width - 2 * (outline + shadow))
    cx = style.x / 100.0 * width
    pad = outline + shadow

    windows = cue_windows(cue_list, duration)
    result: list[CueLayout] = []
    for index, (cue, (start, end)) in enumerate(zip(cue_list, windows)):
        lines: list[list[dict[str, Any]]] = cue.get("lines") or []
        texts = [[display_text(str(word.get("text", "")), style, script) for word in line] for line in lines]
        texts = [[text for text in line if text] for line in texts]
        texts = [line for line in texts if line]
        if not texts:
            continue

        # Ink extents of this cue decide the line pitch (lines never collide).
        ink_ascent = max(shaper.ink_extents(text)[0] for line in texts for text in line)
        ink_descent = max(shaper.ink_extents(text)[1] for line in texts for text in line)

        def measure(em: float) -> tuple[list[list[float]], list[float]]:
            widths = [
                [shaper.width(text, em, letter_spacing) for text in line]
                for line in texts
            ]
            emoji_w = EMOJI_ADVANCE * em if style.emoji else 0.0
            gap = EMOJI_GAP * em
            line_widths = []
            for line_index, line in enumerate(texts):
                total = sum(widths[line_index])
                if spaced:
                    total += (len(line) - 1) * (shaper.space_width(em) * style.word_spacing + letter_spacing)
                if style.emoji:
                    total += sum((emoji_w + gap) for i, word in enumerate(lines[line_index]) if word.get("emoji"))
                line_widths.append(total)
            return widths, line_widths

        em = base_em
        widths, line_widths = measure(em)
        widest = max(line_widths)
        if widest > max_width:
            em = base_em * max(MIN_SHRINK, max_width / widest)
            widths, line_widths = measure(em)
            widest = max(line_widths)
            # Legibility beats the requested width, but nothing may run off the
            # frame, so a line that is still too wide is shrunk until it fits.
            frame_limit = width - 2 * pad
            if widest > frame_limit:
                em *= max(0.05, frame_limit / widest)
                widths, line_widths = measure(em)

        pitch = (ink_ascent + ink_descent + LINE_GAP) * em * style.line_spacing
        line_count = len(texts)
        if style.anchor == "bottom":
            last_baseline = height * (1.0 - style.y / 100.0) - pad - anchor_ink[1] * em
        elif style.anchor == "top":
            last_baseline = height * style.y / 100.0 + pad + anchor_ink[0] * em + (line_count - 1) * pitch
        else:
            block_height = (line_count - 1) * pitch + (anchor_ink[0] + anchor_ink[1]) * em
            first_baseline = height * style.y / 100.0 - block_height / 2.0 + anchor_ink[0] * em
            last_baseline = first_baseline + (line_count - 1) * pitch

        space = shaper.space_width(em) * style.word_spacing + letter_spacing
        emoji_advance = EMOJI_ADVANCE * em
        emoji_gap = EMOJI_GAP * em
        emoji_top_offset = EMOJI_TOP * EMOJI_BITMAP[1] * EMOJI_EM * em

        words: list[WordLayout] = []
        position = 0
        for line_index, line in enumerate(texts):
            baseline = last_baseline - (line_count - 1 - line_index) * pitch
            line_width = line_widths[line_index]
            cursor = cx + line_width / 2.0 if rtl else cx - line_width / 2.0
            direction = -1.0 if rtl else 1.0
            for word_index, text in enumerate(line):
                source = lines[line_index][word_index]
                word_width = widths[line_index][word_index]
                centre = cursor + direction * word_width / 2.0
                cursor += direction * word_width
                emoji = source.get("emoji") if style.emoji else None
                emoji_left = emoji_top = None
                if emoji:
                    left = cursor + direction * emoji_gap if not rtl else cursor - emoji_gap - emoji_advance
                    emoji_left = left
                    emoji_top = baseline - emoji_top_offset
                    cursor += direction * (emoji_advance + emoji_gap)
                if word_index + 1 < len(line) and spaced:
                    cursor += direction * space

                word_start = float(source.get("start", start))
                word_end = float(source.get("end", word_start))
                word_ascent, word_descent = shaper.ink_extents(text)
                box_left, box_right = shaper.ink_box(text)
                words.append(
                    WordLayout(
                        index=position,
                        text=text,
                        raw=str(source.get("text", text)),
                        line=line_index,
                        cx=centre,
                        baseline=baseline,
                        width=word_width,
                        start=word_start,
                        end=max(word_end, word_start),
                        active_end=word_end,
                        emphasis=bool(source.get("emphasis")),
                        ascent=word_ascent * em,
                        descent=word_descent * em,
                        ink_left=box_left * em - word_width / 2.0,
                        ink_right=box_right * em - word_width / 2.0,
                        rtl=rtl,
                        emoji=emoji,
                        emoji_left=emoji_left,
                        emoji_top=emoji_top,
                        emoji_size=EMOJI_EM * em if emoji else 0.0,
                    )
                )
                position += 1

        # Highlight window: a word stays active until the next one starts,
        # unless there is a long pause.
        for word_index, word in enumerate(words):
            if word_index + 1 < len(words):
                following = words[word_index + 1]
                if following.start - word.end < 0.6:
                    word.active_end = max(word.end, following.start)
                else:
                    word.active_end = word.end + 0.15
            else:
                word.active_end = end

        result.append(
            CueLayout(
                index=index,
                start=start,
                end=end,
                words=words,
                em=em,
                ink_ascent=ink_ascent * em,
                ink_descent=ink_descent * em,
                lines=[" ".join(line) if spaced else "".join(line) for line in texts],
            )
        )

    return Layout(
        width=width,
        height=height,
        scale=scale,
        style=style,
        font=font,
        family=family,
        script=script,
        rtl=rtl,
        em=base_em,
        cues=result,
        native=native,
    )
