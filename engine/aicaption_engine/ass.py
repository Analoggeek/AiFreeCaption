"""ASS (Advanced SubStation Alpha) generation.

The engine does not hand libass a caption line and hope for the best: every
word becomes its own absolutely positioned event, so a word can pop, bounce,
fill or glow while its neighbours stay exactly where the layout put them.

Colour model
------------
ASS colours are ``&HAABBGGRR`` (alpha 00 = opaque).  ``\\1c`` is the fill,
``\\3c`` the outline, ``\\4c``/``\\4a`` the drop shadow, ``\\2c``/``\\2a`` the
"secondary" colour used by karaoke fills.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from .layout import COLOR_FADE, CueLayout, Layout, WordLayout
from .motion import cue_events, pieces, quantize, word_appear_time
from .styles import Style

ZERO_WIDTH_SPACE = "\u200b"

EVENT_FORMAT = "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"
STYLE_FORMAT = (
    "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
    "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
    "Alignment, MarginL, MarginR, MarginV, Encoding"
)

RGB = tuple[int, int, int]


def hex_to_rgb(value: str) -> RGB:
    value = value.lstrip("#")
    return int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16)


def ass_color(rgb: RGB, alpha: float = 1.0) -> str:
    """``&HAABBGGRR`` with *alpha* in 0..1 (1 = opaque)."""
    a = max(0, min(255, round((1.0 - alpha) * 255)))
    return f"&H{a:02X}{rgb[2]:02X}{rgb[1]:02X}{rgb[0]:02X}"


def inline_color(rgb: RGB) -> str:
    """``&HBBGGRR&`` for inline ``\\1c``-style tags."""
    return f"&H{rgb[2]:02X}{rgb[1]:02X}{rgb[0]:02X}&"


def lerp_color(a: RGB, b: RGB, t: float) -> RGB:
    t = 0.0 if t < 0 else 1.0 if t > 1 else t
    return tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3))  # type: ignore[return-value]


def ass_time(seconds: float) -> str:
    """ASS timestamps have centisecond precision: ``H:MM:SS.cc``."""
    cs = max(0, round(seconds * 100))
    return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"


def escape_text(text: str) -> str:
    """Make arbitrary text safe inside an ASS event.

    ``{``/``}`` open override blocks and a backslash starts a tag, so they are
    escaped; a backslash followed by a zero-width space is rendered literally
    by libass without turning the next letter into a tag.
    """
    return text.replace("\\", "\\" + ZERO_WIDTH_SPACE).replace("{", "\\{").replace("}", "\\}")


def ass_matrix(name: str | None, height: int, full_range: bool = False) -> str:
    """``YCbCr Matrix`` header value for a video colour matrix.

    libass converts caption colours into the frame's YUV with this matrix (and
    range), so it has to be what the video itself uses - otherwise a saturated
    yellow or cyan comes out visibly shifted, and on full-range frames white
    would be drawn as 235.
    """
    key = (name or "").lower()
    if key in ("bt709", "itu709", "bt2020", "bt2020nc", "bt2020c"):
        matrix = "709"
    elif key in ("bt601", "itu601", "smpte170m", "bt470bg", "bt470", "fcc", "smpte240m"):
        matrix = "601"
    else:
        matrix = "709" if height >= 720 else "601"
    return f"{'PC' if full_range else 'TV'}.{matrix}"


@dataclass
class Segment:
    """One event of a word: a span of time in which scale and offset are linear."""

    start: float
    end: float
    scale_from: float
    scale_to: float
    transition_end: float | None = None  # absolute time; None = static
    dx_from: float = 0.0  # px pushed by a growing neighbour at the start
    dx_to: float = 0.0  # ... and at the end
    slide: bool = False  # enter from below instead of scaling

    @property
    def moving(self) -> bool:
        return (
            self.slide
            or abs(self.scale_to - self.scale_from) > 1e-6
            or abs(self.dx_to - self.dx_from) > 1e-3
        )

    @property
    def layer(self) -> int:
        return 2 if max(self.scale_from, self.scale_to) > 1.0001 else 1


@dataclass
class ColourChange:
    time: float
    start: RGB
    end: RGB


def _ms(seconds: float) -> int:
    return max(0, round(seconds * 1000))


def _cs(seconds: float) -> int:
    return max(0, round(seconds * 100))


class AssBuilder:
    """Turns a :class:`~aicaption_engine.layout.Layout` into an ASS document."""

    def __init__(
        self,
        layout: Layout,
        title: str = "AI Caption Pro",
        matrix: str | None = None,
        full_range: bool = False,
    ) -> None:
        self.layout = layout
        self.style: Style = layout.style
        self.title = title
        self.matrix = matrix
        self.full_range = full_range
        self.font = layout.font
        self.scale = layout.scale
        self.lines: list[str] = []

    # -- document ----------------------------------------------------------
    def build(self) -> str:
        self.lines = []
        self._header()
        self._styles()
        self.lines.append("[Events]")
        self.lines.append(EVENT_FORMAT)
        for cue in self.layout.cues:
            if self.layout.native:
                self._native_cue(cue)
            else:
                self._cue(cue)
        return "\n".join(self.lines) + "\n"

    def _header(self) -> None:
        layout = self.layout
        matrix = ass_matrix(self.matrix, layout.height, self.full_range)
        self.lines.extend(
            [
                "[Script Info]",
                f"Title: {self.title}",
                "ScriptType: v4.00+",
                f"PlayResX: {layout.width}",
                f"PlayResY: {layout.height}",
                "WrapStyle: 2",
                "ScaledBorderAndShadow: yes",
                f"YCbCr Matrix: {matrix}",
                "",
            ]
        )

    def _styles(self) -> None:
        style = self.style
        outline = 0.0 if style.box else style.outline * self.scale
        shadow = 0.0 if style.box else style.shadow * self.scale
        self.lines.extend(
            [
                "[V4+ Styles]",
                STYLE_FORMAT,
                "Style: Cap,{family},{size:.2f},{primary},{secondary},{outline_c},{back},0,{italic},0,0,100,100,{fsp:.2f},0,1,{outline:.2f},{shadow:.2f},2,0,0,0,1".format(
                    family=self.layout.family,
                    size=self.font.ass_size(self.layout.em),
                    primary=ass_color(hex_to_rgb(style.text_color)),
                    secondary=ass_color(hex_to_rgb(style.active_color)),
                    outline_c=ass_color(hex_to_rgb(style.outline_color)),
                    back=ass_color(hex_to_rgb(style.shadow_color), style.shadow_opacity),
                    italic=1 if style.italic else 0,
                    fsp=style.letter_spacing * self.scale,
                    outline=outline,
                    shadow=shadow,
                ),
                "",
            ]
        )

    def _event(self, layer: int, start: float, end: float, text: str) -> None:
        if end - start < 0.01:
            end = start + 0.01
        self.lines.append(f"Dialogue: {layer},{ass_time(start)},{ass_time(end)},Cap,,0,0,0,,{text}")

    # -- helpers -----------------------------------------------------------
    def _size_tag(self, cue: CueLayout) -> str:
        return f"\\fs{self.font.ass_size(cue.em):.2f}"

    def _position(self, cue: CueLayout, word: WordLayout, seg: Segment) -> str:
        """``\\pos``/``\\move`` that keep the ink centre of the word in place.

        With ``\\an2`` libass pins the bottom of the line box to *y* and scales
        from there, so the anchor is moved by the descent that scaling adds.
        """
        desc = self.font.win_descent * cue.em
        half = (word.ascent - word.descent) / 2.0

        def corner(scale: float, dx: float) -> tuple[float, float]:
            return word.cx + dx, word.centre_y + (half + desc) * scale

        x0, y0 = corner(seg.scale_from, seg.dx_from)
        if not seg.moving:
            return f"\\an2\\pos({x0:.2f},{y0:.2f})"
        duration = _ms((seg.transition_end or seg.end) - seg.start)
        if seg.slide:
            distance = self.style.animation_params["distance"] * self.scale
            return f"\\an2\\move({x0:.2f},{y0 + distance:.2f},{x0:.2f},{y0:.2f},0,{duration})"
        x1, y1 = corner(seg.scale_to, seg.dx_to)
        return f"\\an2\\move({x0:.2f},{y0:.2f},{x1:.2f},{y1:.2f},0,{duration})"

    def _scale_tags(self, seg: Segment) -> str:
        tags = f"\\fscx{seg.scale_from * 100:.2f}\\fscy{seg.scale_from * 100:.2f}"
        if not seg.slide and seg.transition_end is not None and abs(seg.scale_to - seg.scale_from) > 1e-6:
            duration = _ms(seg.transition_end - seg.start)
            tags += f"\\t(0,{duration},\\fscx{seg.scale_to * 100:.2f}\\fscy{seg.scale_to * 100:.2f})"
        return tags

    @staticmethod
    def _colour_tags(seg: Segment, initial: RGB, changes: Iterable[ColourChange], tag: str = "1c") -> str:
        """Static colour at the segment start plus the transitions inside it."""
        current = initial
        tags = ""
        for change in sorted(changes, key=lambda item: item.time):
            finish = change.time + COLOR_FADE
            if finish <= seg.start + 1e-6:
                current = change.end
                continue
            if change.time >= seg.end - 1e-6:
                continue
            if change.time <= seg.start + 1e-6:
                current = lerp_color(change.start, change.end, (seg.start - change.time) / COLOR_FADE)
                duration = _ms(finish - seg.start)
                if duration > 0:
                    tags += f"\\t(0,{duration},\\{tag}{inline_color(change.end)})"
            else:
                begin = _ms(change.time - seg.start)
                tags += f"\\t({begin},{begin + _ms(COLOR_FADE)},\\{tag}{inline_color(change.end)})"
        return f"\\{tag}{inline_color(current)}{tags}"

    def _fade_tags(self, cue: CueLayout, seg: Segment) -> str:
        style = self.style
        cue_start = quantize(cue.start)
        cue_end = quantize(cue.end)
        if style.animation == "fade":
            duration = _ms(style.animation_params["duration"] / 1000.0)
            fade_in = duration if abs(seg.start - cue_start) < 1e-6 else 0
            fade_out = duration if abs(seg.end - cue_end) < 1e-6 else 0
        elif style.animation == "word" and seg.start > cue_start + 1e-6:
            fade_in, fade_out = 80, 0
        elif seg.slide:
            fade_in, fade_out = _ms((seg.transition_end or seg.end) - seg.start), 0
        else:
            return ""
        return f"\\fad({fade_in},{fade_out})" if (fade_in or fade_out) else ""

    def _text_colours(self, cue: CueLayout, word: WordLayout) -> tuple[RGB, RGB, list[ColourChange]]:
        """(base, active, transitions) for the fill of a word."""
        style = self.style
        base = hex_to_rgb(style.emphasis_color if word.emphasis else style.text_color)
        active = hex_to_rgb(style.box_active_text_color if style.box else style.active_color)
        if style.active_mode == "none":
            return base, base, []
        if style.active_mode == "phrase":
            return (base if word.emphasis else active), active, []
        changes = [ColourChange(word.start, base, active)]
        if word.active_end < cue.end - 0.02:
            changes.append(ColourChange(word.active_end, active, base))
        return base, active, changes

    def _box_colours(self, cue: CueLayout, word: WordLayout) -> tuple[RGB, RGB, list[ColourChange]]:
        style = self.style
        base = hex_to_rgb(style.box_color)
        active = hex_to_rgb(style.box_active_color)
        if style.active_mode == "none":
            return base, base, []
        if style.active_mode == "phrase":
            return active, active, []
        changes = [ColourChange(word.start, base, active)]
        if word.active_end < cue.end - 0.02:
            changes.append(ColourChange(word.active_end, active, base))
        return base, active, changes

    def _segments(
        self,
        cue: CueLayout,
        word: WordLayout,
        events: list[tuple[float, float, float, float, float]],
    ) -> list[Segment]:
        """Events of one word, from the moment it appears until the cue ends.

        The motion timeline (:mod:`aicaption_engine.motion`) is already clipped
        to the cue and quantised to centiseconds, so consecutive segments share
        their boundaries exactly and nothing bleeds into the next cue.
        """
        style = self.style
        first = word_appear_time(style, cue, word)
        segments = [
            Segment(
                start=piece.start,
                end=piece.end,
                scale_from=piece.scale_from,
                scale_to=piece.scale_to,
                transition_end=piece.end,
                dx_from=piece.dx_from,
                dx_to=piece.dx_to,
            )
            for piece in pieces(events, first, quantize(cue.end))
        ]
        if style.animation == "slide" and segments:
            duration = max(0.02, style.animation_params["duration"] / 1000.0)
            segments[0].slide = True
            segments[0].transition_end = min(segments[0].end, segments[0].start + duration)
        return segments

    # -- box shapes --------------------------------------------------------
    @staticmethod
    def _box_path(width: float, height: float, radius: float) -> str:
        r = max(0.0, min(radius, width / 2.0, height / 2.0))
        w, h = width, height
        if r < 0.5:
            return f"m 0 0 l {w:.2f} 0 {w:.2f} {h:.2f} 0 {h:.2f}"
        return (
            f"m {r:.2f} 0 l {w - r:.2f} 0 b {w:.2f} 0 {w:.2f} 0 {w:.2f} {r:.2f} "
            f"l {w:.2f} {h - r:.2f} b {w:.2f} {h:.2f} {w:.2f} {h:.2f} {w - r:.2f} {h:.2f} "
            f"l {r:.2f} {h:.2f} b 0 {h:.2f} 0 {h:.2f} 0 {h - r:.2f} "
            f"l 0 {r:.2f} b 0 0 0 0 {r:.2f} 0"
        )

    def _box_event(
        self,
        cue: CueLayout,
        word: WordLayout,
        seg: Segment,
        initial: RGB,
        changes: list[ColourChange],
    ) -> None:
        style = self.style
        pad_x = style.box_padding * self.scale
        pad_y = style.box_padding * self.scale * 0.55
        half = word.width / 2.0 + pad_x
        top_extent = cue.ink_ascent + pad_y
        width = half * 2.0
        height = top_extent + cue.ink_descent + pad_y
        radius = style.box_padding * self.scale * 0.45

        box_top = word.baseline - top_extent

        def corner(scale: float, dx: float) -> tuple[float, float]:
            # Scale about the ink centre of the word so the box stays locked
            # to the text while it pops.
            return (
                word.cx + dx - half * scale,
                word.centre_y - (word.centre_y - box_top) * scale,
            )

        x0, y0 = corner(seg.scale_from, seg.dx_from)
        if seg.slide:
            distance = style.animation_params["distance"] * self.scale
            duration = _ms((seg.transition_end or seg.end) - seg.start)
            position = f"\\an7\\move({x0:.2f},{y0 + distance:.2f},{x0:.2f},{y0:.2f},0,{duration})"
        elif seg.moving:
            x1, y1 = corner(seg.scale_to, seg.dx_to)
            duration = _ms((seg.transition_end or seg.end) - seg.start)
            position = f"\\an7\\move({x0:.2f},{y0:.2f},{x1:.2f},{y1:.2f},0,{duration})"
        else:
            position = f"\\an7\\pos({x0:.2f},{y0:.2f})"
        tags = position + self._scale_tags(seg) + "\\p1\\bord0\\shad0"
        tags += self._colour_tags(seg, initial, changes, tag="1c")
        tags += f"\\1a&H{max(0, min(255, round((1.0 - style.box_opacity) * 255))):02X}&"
        tags += self._fade_tags(cue, seg)
        self._event(0, seg.start, seg.end, "{" + tags + "}" + self._box_path(width, height, radius))

    # -- cues --------------------------------------------------------------
    def _cue(self, cue: CueLayout) -> None:
        style = self.style
        motion = cue_events(cue, style)
        for word in cue.words:
            base, active, changes = self._text_colours(cue, word)
            if style.animation == "karaoke":
                self._karaoke_word(cue, word, base, active)
                continue
            if style.animation == "glow":
                # A tube lights up through its glow, so the fill keeps its own
                # colour; a fill that changed too would vanish inside a glow of
                # the same colour.
                active, changes = base, []
            box_base, box_active, box_changes = self._box_colours(cue, word)
            for seg in self._segments(cue, word, motion[word.index]):
                tags = self._size_tag(cue) + self._position(cue, word, seg) + self._scale_tags(seg)
                tags += self._colour_tags(seg, base, changes, tag="1c")
                tags += self._fade_tags(cue, seg)
                self._event(seg.layer, seg.start, seg.end, "{" + tags + "}" + escape_text(word.text))
                if style.animation == "glow":
                    self._glow_event(cue, word, seg)
                if style.box:
                    self._box_event(cue, word, seg, box_base, box_changes)

    def _glow_event(self, cue: CueLayout, word: WordLayout, seg: Segment) -> None:
        style = self.style
        params = style.animation_params
        strength = params["strength"] * self.scale
        radius = params["radius"] * self.scale
        base = hex_to_rgb(style.outline_color)
        active = hex_to_rgb(style.active_color)
        changes: list[ColourChange] = []
        if style.active_mode == "word":
            changes = [ColourChange(word.start, base, active)]
            if word.active_end < cue.end - 0.02:
                changes.append(ColourChange(word.active_end, active, base))
        elif style.active_mode == "phrase":
            base = active
        tags = self._size_tag(cue) + self._position(cue, word, seg) + self._scale_tags(seg)
        tags += f"\\1a&HFF&\\bord{strength:.2f}\\blur{radius:.2f}\\shad0"
        tags += self._colour_tags(seg, base, changes, tag="3c")
        self._event(0, seg.start, seg.end, "{" + tags + "}" + escape_text(word.text))

    def _karaoke_word(self, cue: CueLayout, word: WordLayout, base: RGB, active: RGB) -> None:
        """Dim until spoken, then a colour fill that follows the voice."""
        style = self.style
        box_base, box_active, _ = self._box_colours(cue, word)
        text = escape_text(word.text)
        position = self._size_tag(cue) + f"\\an2\\pos({word.cx:.2f},{word.baseline + self.font.win_descent * cue.em:.2f})"
        if word.start > cue.start + 0.01:
            self._event(1, cue.start, word.start, "{" + position + f"\\1c{inline_color(base)}\\1a&H80&" + "}" + text)
            if style.box:
                self._box_event(cue, word, Segment(cue.start, word.start, 1.0, 1.0), box_base, [])
        duration = max(1, _cs(word.end - word.start))
        tags = position + f"\\1c{inline_color(active)}\\2c{inline_color(base)}\\2a&H80&\\k0\\kf{duration}"
        self._event(1, word.start, cue.end, "{" + tags + "}" + text)
        if style.box:
            self._box_event(cue, word, Segment(word.start, cue.end, 1.0, 1.0), box_active, [])

    # -- system-font scripts ----------------------------------------------
    def _native_cue(self, cue: CueLayout) -> None:
        """One event per line; libass lays the text out with the system font."""
        style = self.style
        joiner = "" if self.layout.script in ("cjk", "thai") else " "
        desc = self.font.win_descent * cue.em
        karaoke = style.animation == "karaoke"
        whole = Segment(cue.start, cue.end, 1.0, 1.0)
        for line_index in range(cue.line_count):
            words = [word for word in cue.words if word.line == line_index]
            if not words:
                continue
            left = min(word.cx - word.width / 2.0 for word in words)
            right = max(word.cx + word.width / 2.0 for word in words)
            parts: list[str] = []
            previous_end = cue.start
            for word in words:
                base, _, changes = self._text_colours(cue, word)
                if karaoke:
                    lead = _cs(word.start - previous_end)
                    duration = max(1, _cs(word.end - word.start))
                    parts.append(f"{{\\k{lead}\\kf{duration}}}" + escape_text(word.text))
                else:
                    parts.append("{" + self._colour_tags(whole, base, changes, tag="1c") + "}" + escape_text(word.text))
                previous_end = word.end
            tags = self._size_tag(cue) + f"\\an2\\pos({(left + right) / 2.0:.2f},{words[0].baseline + desc:.2f})"
            if karaoke:
                tags += f"\\1c{inline_color(hex_to_rgb(style.active_color))}"
                tags += f"\\2c{inline_color(hex_to_rgb(style.text_color))}\\2a&H80&"
            if style.animation in ("fade", "typewriter", "word"):
                duration = _ms(style.animation_params["duration"] / 1000.0) or 80
                tags += f"\\fad({duration},{duration})"
            self._event(1, cue.start, cue.end, "{" + tags + "}" + joiner.join(parts))


def build_ass(
    layout: Layout,
    title: str = "AI Caption Pro",
    matrix: str | None = None,
    full_range: bool = False,
) -> str:
    """ASS document for *layout*.

    *matrix* is the colour matrix of the video the captions are burned into
    and *full_range* says whether it uses full-range YUV; both only affect how
    libass converts the style colours.
    """
    return AssBuilder(layout, title, matrix, full_range).build()
