"""Per-word motion: the scale of a word and the push it causes its neighbours.

A word that pops grows around its own centre.  If its neighbours stayed where
they were, the growing word would cover them, so every scale transition also
pushes the words on the same line away by exactly half of the width the active
word gains - the gaps between words stay constant while the line breathes.

Both effects are piecewise-linear in time, which is what libass can express
with ``\\move`` (position) and ``\\t`` (scale) on one event per linear piece.
The same timeline drives the box shapes and the emoji sprites, so everything
on a line moves together.

All times are quantised to centiseconds, the resolution of ASS timestamps, so
the events of one word tile exactly and never overlap.
"""

from __future__ import annotations

from dataclasses import dataclass

from .layout import HOLD_AFTER_POP, CueLayout, WordLayout
from .styles import Style

CS = 0.01  # s - ASS timestamp resolution
EPSILON = 1e-6
TYPED_ANIMATIONS = ("typewriter", "word")


def quantize(time: float) -> float:
    """Round *time* to the nearest centisecond (the same way ASS does)."""
    return round(time / CS) * CS


@dataclass(frozen=True)
class Piece:
    """A span of time during which scale and offset change linearly."""

    start: float
    end: float
    scale_from: float
    scale_to: float
    dx_from: float
    dx_to: float

    @property
    def moving(self) -> bool:
        return abs(self.scale_to - self.scale_from) > EPSILON or abs(self.dx_to - self.dx_from) > 1e-3


def is_typed(style: Style) -> bool:
    """True when words appear one by one instead of with the whole cue."""
    return style.animation in TYPED_ANIMATIONS


def cue_window(cue: CueLayout) -> tuple[float, float]:
    """(start, end) of a cue as libass sees it: centisecond resolution."""
    return quantize(cue.start), quantize(cue.end)


def word_appear_time(style: Style, cue: CueLayout, word: WordLayout) -> float:
    """When a word becomes visible."""
    return quantize(max(cue.start, word.start)) if is_typed(style) else quantize(cue.start)


def own_scale_transitions(
    style: Style, cue: CueLayout, word: WordLayout
) -> list[tuple[float, float, float, float]]:
    """``(start, end, from, to)`` scale transitions of one word (unclipped)."""
    params = style.animation_params
    peak = params["scale"]
    duration = max(0.02, params["duration"] / 1000.0)
    if style.animation not in ("pop", "bounce", "scale"):
        return []
    if style.active_mode == "phrase":
        return [(cue.start, cue.start + duration, 1.0, peak)]
    if style.active_mode != "word":
        return []
    start = max(cue.start, word.start)
    if style.animation == "pop":
        release = max(word.end, start + duration + HOLD_AFTER_POP)
        return [(start, start + duration, 1.0, peak), (release, release + duration, peak, 1.0)]
    if style.animation == "scale":
        return [(start, start + duration, 1.0, peak)]
    small = 1.0 + (peak - 1.0) * 0.4
    clock = start
    transitions: list[tuple[float, float, float, float]] = []
    for span, scale_from, scale_to in (
        (duration, 1.0, peak),
        (duration * 0.8, peak, 1.0),
        (duration * 0.45, 1.0, small),
        (duration * 0.45, small, 1.0),
    ):
        transitions.append((clock, clock + span, scale_from, scale_to))
        clock += span
    return transitions


def cue_events(cue: CueLayout, style: Style) -> list[list[tuple[float, float, float, float, float]]]:
    """Per word: ``(start, end, scale_from, scale_to, push)`` events.

    ``push`` is the horizontal offset (px) the word gains during the event
    because a neighbour is growing.  Events are clipped to the cue, so a word
    never animates into the next cue.
    """
    words = cue.words
    events: list[list[tuple[float, float, float, float, float]]] = [[] for _ in words]
    cue_start = quantize(cue.start)
    cue_end = quantize(cue.end)
    for index, word in enumerate(words):
        for t0, t1, scale_from, scale_to in own_scale_transitions(style, cue, word):
            t0 = quantize(max(t0, cue_start))
            t1 = quantize(min(t1, cue_end))
            if t1 - t0 < CS / 2:
                continue
            events[index].append((t0, t1, scale_from, scale_to, 0.0))
            delta = scale_to - scale_from
            if abs(delta) <= EPSILON:
                continue
            # A scaled word reaches further by ``extent * (to - from)`` on
            # each side (ink can overhang the advance box), so every word
            # further along the line gives way by exactly that much and all
            # gaps on that side stay constant.
            for other, other_events in enumerate(events):
                if other == index or words[other].line != word.line:
                    continue
                if other < index:
                    other_events.append((t0, t1, 1.0, 1.0, -word.extent_left * delta))
                else:
                    other_events.append((t0, t1, 1.0, 1.0, word.extent_right * delta))
    for items in events:
        items.sort(key=lambda item: (item[0], item[1]))
    return events


def evaluate(events: list[tuple[float, float, float, float, float]], time: float) -> tuple[float, float]:
    """(scale, dx) of a word at *time*."""
    scale = 1.0
    dx = 0.0
    for t0, t1, scale_from, scale_to, push in events:
        if time <= t0:
            continue
        k = 1.0 if time >= t1 else (time - t0) / (t1 - t0)
        scale += (scale_to - scale_from) * k
        dx += push * k
    return scale, dx


def pieces(
    events: list[tuple[float, float, float, float, float]], start: float, end: float
) -> list[Piece]:
    """Split ``[start, end]`` into linear pieces at every motion boundary."""
    end = max(end, start + CS)
    cuts = {start, end}
    for t0, t1, _, _, _ in events:
        for value in (t0, t1):
            if start < value < end:
                cuts.add(value)
    ordered = sorted(cuts)
    result: list[Piece] = []
    for a, b in zip(ordered, ordered[1:]):
        if b - a < CS / 2:
            continue
        scale_a, dx_a = evaluate(events, a)
        scale_b, dx_b = evaluate(events, b)
        result.append(Piece(a, b, scale_a, scale_b, dx_a, dx_b))
    if not result:
        scale, dx = evaluate(events, start)
        result.append(Piece(start, end, scale, scale, dx, dx))
    return result


def word_timeline(style: Style, cue: CueLayout, word: WordLayout, events: list | None = None) -> list[Piece]:
    """Visible pieces of one word from the moment it appears to the cue end."""
    if events is None:
        events = cue_events(cue, style)[word.index]
    first = word_appear_time(style, cue, word)
    return pieces(events, first, quantize(cue.end))


def emoji_offset(word: WordLayout, scale: float, dx: float, rtl: bool) -> float:
    """Horizontal shift of a word's emoji when the word scales or is pushed."""
    growth = word.width / 2.0 * (scale - 1.0)
    return dx - growth if rtl else dx + growth
