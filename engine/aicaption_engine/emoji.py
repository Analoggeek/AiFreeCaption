"""Colour emoji sprites composited over the burned-in captions.

libass renders text outlines only - it cannot draw the colour bitmaps of an
emoji font - so emoji are pre-rendered with Pillow from the bundled Noto Color
Emoji (CBDT) face and composited by FFmpeg as a transparent overlay.

The overlay is one extra FFmpeg input: a raw RGBA stream of the *band* of the
frame that can ever contain an emoji (the caption area), written straight into
FFmpeg's stdin.  A frame of the band is only redrawn when an emoji actually
moves, so a video with a few hundred emoji costs a few hundred small images,
and the emoji follow their words frame-accurately at any frame rate.
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator

from .layout import EMOJI_BITMAP, EMOJI_TOP, CueLayout, Layout, WordLayout
from .motion import cue_events, cue_window, emoji_offset, evaluate, word_appear_time

STRIKE_PX = 109  # pixels per em of the bundled CBDT strike (136 x 128 bitmaps)
BAND_PADDING = 2  # px kept around the emoji so antialiased edges are not cut
APPEAR_DELAY = 0.005  # s - an emoji never shows before the word it belongs to

# (word index, scale, horizontal push) of every emoji visible in one frame.
State = tuple[tuple[int, float, float], ...]


def emoji_box(word: WordLayout, scale: float, dx: float, rtl: bool) -> tuple[float, float, float]:
    """(left, top, size) of the sprite of *word* while the word is scaled."""
    size = word.emoji_size * scale
    baseline = word.centre_y + (word.ascent - word.descent) / 2.0 * scale
    left = (word.emoji_left or 0.0) + emoji_offset(word, scale, dx, rtl)
    top = baseline - EMOJI_TOP * EMOJI_BITMAP[1] * size
    return left, top, size


class SpriteRenderer:
    """Renders single emoji from the bundled colour bitmap font."""

    def __init__(self, font_path: str | Path) -> None:
        from PIL import ImageFont

        self._font = ImageFont.truetype(str(font_path), STRIKE_PX)
        self._cache: dict[tuple[str, int], Any] = {}
        self._missing: bytes | None = None

    def _blank(self) -> Any:
        from PIL import Image

        return Image.new(
            "RGBA",
            (round(EMOJI_BITMAP[0] * STRIKE_PX), round(EMOJI_BITMAP[1] * STRIKE_PX)),
            (0, 0, 0, 0),
        )

    def _missing_glyph(self) -> bytes:
        """Pixels of the font's .notdef glyph (what a missing code point draws)."""
        if self._missing is None:
            from PIL import ImageDraw

            canvas = self._blank()
            ImageDraw.Draw(canvas).text((0, 0), "\uffff", font=self._font, embedded_color=True)
            self._missing = canvas.tobytes()
        return self._missing

    def sprite(self, value: str, em: float) -> Any | None:
        """RGBA image of *value* at *em* pixels, or None when unsupported.

        Sequences such as ``❤️`` (base + variation selector) are drawn as their
        first code point, which is what the bundled subset contains.  Code
        points the font does not have are reported as missing instead of
        drawing the font's placeholder box.
        """
        from PIL import Image, ImageDraw

        if not value:
            return None
        key = (value[0], max(1, round(em)))
        if key in self._cache:
            return self._cache[key]
        canvas = self._blank()
        try:
            ImageDraw.Draw(canvas).text((0, 0), value[0], font=self._font, embedded_color=True)
        except Exception:  # pragma: no cover - exotic code points
            canvas = None
        if canvas is not None:
            if canvas.getbbox() is None or canvas.tobytes() == self._missing_glyph():
                canvas = None
        if canvas is not None:
            scale = key[1] / STRIKE_PX
            size = (
                max(1, round(canvas.width * scale)),
                max(1, round(canvas.height * scale)),
            )
            canvas = canvas.resize(size, Image.LANCZOS)
        self._cache[key] = canvas
        return canvas


def _paste(frame: Any, sprite: Any, x: int, y: int) -> bool:
    """Alpha-composite *sprite* at (x, y), clipping to *frame*."""
    left = max(0, x)
    top = max(0, y)
    right = min(frame.width, x + sprite.width)
    bottom = min(frame.height, y + sprite.height)
    if right <= left or bottom <= top:
        return False
    if (left, top, right, bottom) != (x, y, x + sprite.width, y + sprite.height):
        sprite = sprite.crop((left - x, top - y, right - x, bottom - y))
    frame.alpha_composite(sprite, (left, top))
    return True


class CueSprites:
    """The emoji of one cue and their motion timeline."""

    def __init__(self, layout: Layout, renderer: SpriteRenderer, cue: CueLayout) -> None:
        self.layout = layout
        self.renderer = renderer
        self.cue = cue
        self.events = cue_events(cue, layout.style)
        self.start, self.end = cue_window(cue)
        self.words = [
            word
            for word in cue.words
            if word.emoji
            and word.emoji_left is not None
            and renderer.sprite(word.emoji, word.emoji_size) is not None
        ]
        self.appear = {
            word.index: word_appear_time(layout.style, cue, word) + APPEAR_DELAY
            for word in self.words
        }

    def contains(self, time: float) -> bool:
        return self.start <= time < self.end

    def __bool__(self) -> bool:
        return bool(self.words)

    def state(self, time: float) -> State:
        """Scale and push of every visible emoji at *time*."""
        items: list[tuple[int, float, float]] = []
        for word in self.words:
            if time + 1e-9 < self.appear[word.index]:
                continue  # typed animation: the word has not been typed yet
            scale, dx = evaluate(self.events[word.index], time)
            items.append((word.index, round(scale, 4), round(dx, 3)))
        return tuple(items)

    def draw(self, state: State, frame: Any, offset_x: int = 0, offset_y: int = 0) -> int:
        """Composite the emoji of *state* into *frame*; returns how many were drawn."""
        by_index = {word.index: word for word in self.words}
        drawn = 0
        for index, scale, dx in state:
            word = by_index[index]
            sprite = self.renderer.sprite(word.emoji, word.emoji_size * scale)
            if sprite is None:
                continue
            left, top, _ = emoji_box(word, scale, dx, self.layout.rtl)
            if _paste(frame, sprite, round(left) - offset_x, round(top) - offset_y):
                drawn += 1
        return drawn

    def bounds(self) -> tuple[float, float, float, float] | None:
        """Bounding box of the emoji over the whole cue."""
        box: list[float] | None = None
        for word in self.words:
            events = self.events[word.index]
            top_scale = 1.0 + sum(max(0.0, item[3] - item[2]) for item in events)
            # Neighbours push in both directions at different times, so the
            # extremes are the sums of the pushes of each sign.
            pushes = [item[4] for item in events]
            leftmost = sum(push for push in pushes if push < 0)
            rightmost = sum(push for push in pushes if push > 0)
            for scale in (1.0, top_scale):
                for dx in (0.0, leftmost, rightmost):
                    left, top, size = emoji_box(word, scale, dx, self.layout.rtl)
                    right = left + EMOJI_BITMAP[0] * size
                    bottom = top + EMOJI_BITMAP[1] * size
                    if box is None:
                        box = [left, top, right, bottom]
                    else:
                        box[0] = min(box[0], left)
                        box[1] = min(box[1], top)
                        box[2] = max(box[2], right)
                        box[3] = max(box[3], bottom)
        return (box[0], box[1], box[2], box[3]) if box else None


def cue_at(layout: Layout, time: float) -> CueLayout | None:
    for cue in layout.cues:
        start, end = cue_window(cue)
        if start <= time < end:
            return cue
    return None


def compose_frame(layout: Layout, renderer: SpriteRenderer, time: float) -> Any | None:
    """Full-frame RGBA image with every emoji visible at *time*, or None."""
    from PIL import Image

    cue = cue_at(layout, time)
    if cue is None:
        return None
    sprites = CueSprites(layout, renderer, cue)
    if not sprites or not sprites.contains(time):
        return None
    state = sprites.state(time)
    if not state:
        return None
    frame = Image.new("RGBA", (layout.width, layout.height), (0, 0, 0, 0))
    return frame if sprites.draw(state, frame) else None


@dataclass
class SpriteStream:
    """Raw RGBA frames of the emoji band, ready to be piped into FFmpeg."""

    x: int
    y: int
    width: int
    height: int
    fps: float
    cues: int
    timeline: "SpriteTimeline"

    @property
    def sprites(self) -> int:
        return self.cues

    def frames(self) -> Iterator[bytes]:
        return iter(self.timeline)


class SpriteTimeline:
    """Produces the band image of every frame of a video.

    The image is only rebuilt when the state changes, so static stretches cost
    one ``write`` of an already rendered buffer.
    """

    def __init__(
        self,
        layout: Layout,
        renderer: SpriteRenderer,
        fps: float,
        band: tuple[int, int, int, int],
        total_frames: int | None,
        sprites: list[CueSprites],
    ) -> None:
        self.layout = layout
        self.renderer = renderer
        self.fps = fps
        self.x, self.y, self.width, self.height = band
        self.total_frames = None if total_frames is None else max(1, total_frames)
        self.sprites = sprites
        self._blank = bytes(self.width * self.height * 4)

    def __len__(self) -> int:
        if self.total_frames is None:
            raise TypeError("an unbounded sprite timeline has no length")
        return self.total_frames

    def frame(self, index: int) -> bytes:
        time = index / self.fps
        for sprites in self.sprites:
            if sprites.contains(time):
                state = sprites.state(time)
                if not state:
                    return self._blank
                from PIL import Image

                image = Image.new("RGBA", (self.width, self.height), (0, 0, 0, 0))
                sprites.draw(state, image, self.x, self.y)
                return image.tobytes()
        return self._blank

    def __iter__(self) -> Iterator[bytes]:
        current_state: State | None = None
        current = self._blank
        cursor = 0
        # ``None`` means "as long as the video lasts": FFmpeg stops reading
        # when the main input ends (the overlay runs with ``shortest=1``).
        indices: range | Iterator[int] = (
            range(self.total_frames) if self.total_frames is not None else itertools.count()
        )
        for index in indices:
            time = index / self.fps
            while cursor < len(self.sprites) and time >= self.sprites[cursor].end:
                cursor += 1
            state: State | None = None
            if cursor < len(self.sprites) and self.sprites[cursor].contains(time):
                state = self.sprites[cursor].state(time)
            if state != current_state:
                current = self.frame(index) if state else self._blank
                current_state = state
            yield current


def build_sprite_stream(
    layout: Layout,
    font_path: str | Path,
    *,
    fps: float = 30.0,
    duration: float | None = None,
) -> SpriteStream | None:
    """Prepare the emoji overlay of a whole video, or None without emoji."""
    if not any(word.emoji for cue in layout.cues for word in cue.words):
        return None
    renderer = SpriteRenderer(font_path)
    sprites = [CueSprites(layout, renderer, cue) for cue in layout.cues]
    sprites = [item for item in sprites if item]
    if not sprites:
        return None

    box: list[float] | None = None
    for item in sprites:
        found = item.bounds()
        if found is None:
            continue
        if box is None:
            box = list(found)
        else:
            box = [
                min(box[0], found[0]),
                min(box[1], found[1]),
                max(box[2], found[2]),
                max(box[3], found[3]),
            ]
    if box is None:
        return None
    x0 = max(0, int(box[0] // 1) - BAND_PADDING)
    y0 = max(0, int(box[1] // 1) - BAND_PADDING)
    x1 = min(layout.width, int(box[2] + 0.999) + BAND_PADDING)
    y1 = min(layout.height, int(box[3] + 0.999) + BAND_PADDING)
    if x1 <= x0 or y1 <= y0:
        return None
    band = (x0, y0, x1 - x0, y1 - y0)
    fps = fps if fps and fps > 0 else 30.0
    total = int(duration * fps) + 2 if duration else None
    timeline = SpriteTimeline(layout, renderer, fps, band, total, sprites)
    return SpriteStream(x0, y0, band[2], band[3], fps, len(sprites), timeline)
