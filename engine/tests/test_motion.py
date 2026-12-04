"""Per-word motion: scale timelines, neighbour pushes, clipping."""

from __future__ import annotations

import pytest

from aicaption_engine.motion import (
    CS,
    cue_events,
    cue_window,
    evaluate,
    pieces,
    quantize,
    word_appear_time,
)


def _previous(cue, word):
    if word.index == 0:
        return None
    before = cue.words[word.index - 1]
    return before if before.line == word.line else None


def _right(word, scale: float, dx: float) -> float:
    return word.cx + dx + word.extent_right * scale


def _left(word, scale: float, dx: float) -> float:
    return word.cx + dx - word.extent_left * scale


def test_pop_rises_and_returns(transcript, make_layout) -> None:
    layout = make_layout(transcript, "hormozi")
    style = layout.style
    word = layout.cues[0].words[1]
    events = cue_events(layout.cues[0], style)[word.index]
    peak = style.animation_params["scale"]
    assert evaluate(events, word.start)[0] == pytest.approx(1.0, abs=1e-6)
    assert evaluate(events, word.start + 0.09)[0] == pytest.approx(peak, abs=1e-3)
    assert evaluate(events, word.start + 0.045)[0] == pytest.approx((1.0 + peak) / 2, abs=1e-3)
    assert evaluate(events, word.end + 0.2)[0] == pytest.approx(1.0, abs=1e-6)


def test_bounce_has_four_steps(transcript, make_layout) -> None:
    layout = make_layout(transcript, "bounce")
    style = layout.style
    peak = style.animation_params["scale"]
    small = 1.0 + (peak - 1.0) * 0.4
    word = layout.cues[0].words[0]
    own = [item for item in cue_events(layout.cues[0], style)[word.index] if item[2] != item[3]]
    assert len(own) == 4
    assert [(item[2], item[3]) for item in own] == [
        (1.0, peak),
        (peak, 1.0),
        (1.0, pytest.approx(small)),
        (pytest.approx(small), 1.0),
    ]
    assert all(item[0] < item[1] for item in own)


def test_scale_stays_up(transcript, make_layout) -> None:
    layout = make_layout(transcript, "beast-yellow")
    cue = layout.cues[0]
    word = cue.words[0]
    events = cue_events(cue, layout.style)[word.index]
    assert evaluate(events, word.start + 0.2)[0] == pytest.approx(layout.style.animation_params["scale"])


def test_events_are_clipped_to_the_cue(transcript, make_layout) -> None:
    """Regression: a word must never animate into the next cue."""
    for animation in ("pop", "bounce", "scale"):
        layout = make_layout(transcript, "hormozi", style={"animation": animation})
        for cue in layout.cues:
            start, end = cue_window(cue)
            for events in cue_events(cue, layout.style):
                for t0, t1, _, _, _ in events:
                    assert start - 1e-9 <= t0 < t1 <= end + 1e-9
                    assert t0 == pytest.approx(quantize(t0))
                    assert t1 == pytest.approx(quantize(t1))


def test_pieces_tile_exactly(transcript, make_layout) -> None:
    layout = make_layout(transcript, "bounce")
    for cue in layout.cues:
        for word in cue.words:
            events = cue_events(cue, layout.style)[word.index]
            first = word_appear_time(layout.style, cue, word)
            timeline = pieces(events, first, quantize(cue.end))
            assert timeline[0].start == pytest.approx(first)
            assert timeline[-1].end == pytest.approx(quantize(cue.end))
            for previous, current in zip(timeline, timeline[1:]):
                assert previous.end == pytest.approx(current.start)
                assert current.end - current.start >= CS / 2
            for piece in timeline:
                mid = (piece.start + piece.end) / 2
                scale, dx = evaluate(events, mid)
                assert piece.scale_from == pytest.approx(evaluate(events, piece.start)[0], abs=1e-6)
                assert piece.scale_to == pytest.approx(evaluate(events, piece.end)[0], abs=1e-6)
                assert scale == pytest.approx((piece.scale_from + piece.scale_to) / 2, abs=1e-6)
                assert dx == pytest.approx((piece.dx_from + piece.dx_to) / 2, abs=1e-3)
            assert any(piece.moving for piece in timeline) == bool(events)


def test_gaps_stay_constant_while_words_pop(transcript, library, make_layout) -> None:
    """Regression: a popped word used to cover its neighbours."""
    for preset in library.ids():
        layout = make_layout(transcript, preset, style={"emoji": True})
        style = layout.style
        for cue in layout.cues:
            events = cue_events(cue, style)
            pairs = [(word, _previous(cue, word)) for word in cue.words if _previous(cue, word)]
            rest = {
                word.index: _left(word, 1.0, 0.0) - _right(previous, 1.0, 0.0)
                for word, previous in pairs
            }
            steps = max(1, int((cue.end - cue.start) / 0.01))
            for step in range(steps + 1):
                time = cue.start + step * 0.01
                for word, previous in pairs:
                    scale_a, dx_a = evaluate(events[previous.index], time)
                    scale_b, dx_b = evaluate(events[word.index], time)
                    gap = _left(word, scale_b, dx_b) - _right(previous, scale_a, dx_a)
                    assert gap == pytest.approx(rest[word.index], abs=0.01), (preset, word.text, time)


def test_push_reaches_every_word_on_the_line(transcript, make_layout) -> None:
    layout = make_layout(transcript, "hormozi", grouping={"maxWords": 5, "maxChars": 60})
    cue = next(cue for cue in layout.cues if len(cue.words) >= 4)
    events = cue_events(cue, layout.style)
    middle = cue.words[1]
    peak_time = middle.start + 0.09
    assert evaluate(events[1], peak_time)[0] > 1.2
    assert evaluate(events[0], peak_time)[1] < 0  # left neighbour moves left
    assert evaluate(events[2], peak_time)[1] > 0  # right neighbour moves right
    assert evaluate(events[3], peak_time)[1] > 0  # ... and so does the one after it


def test_typed_animations_appear_word_by_word(transcript, make_layout) -> None:
    layout = make_layout(transcript, "typewriter")
    cue = layout.cues[0]
    assert word_appear_time(layout.style, cue, cue.words[0]) == quantize(cue.start)
    assert word_appear_time(layout.style, cue, cue.words[2]) == quantize(cue.words[2].start)
    plain = make_layout(transcript, "hormozi")
    assert word_appear_time(plain.style, plain.cues[0], plain.cues[0].words[2]) == quantize(
        plain.cues[0].start
    )


def test_phrase_mode_scales_the_whole_cue(transcript, make_layout) -> None:
    layout = make_layout(transcript, "hormozi", style={"activeMode": "phrase"})
    cue = layout.cues[0]
    events = cue_events(cue, layout.style)
    for item in events:
        assert evaluate(item, cue.start + 0.09)[0] == pytest.approx(1.25, abs=1e-3)
        assert evaluate(item, cue.end)[0] == pytest.approx(1.25, abs=1e-3)


def test_no_motion_without_active_words(transcript, make_layout) -> None:
    layout = make_layout(transcript, "hormozi", style={"activeMode": "none"})
    for cue in layout.cues:
        assert all(not events for events in cue_events(cue, layout.style))


def test_karaoke_and_glow_have_no_scale(transcript, make_layout) -> None:
    for animation in ("karaoke", "glow", "none", "fade", "typewriter", "word", "slide"):
        layout = make_layout(transcript, "hormozi", style={"animation": animation})
        for cue in layout.cues:
            for events in cue_events(cue, layout.style):
                assert all(item[2] == item[3] for item in events)


def test_zero_duration_animation_does_not_break(transcript, make_layout) -> None:
    layout = make_layout(
        transcript, "hormozi", style={"animationParams": {"scale": 1.3, "duration": 0}}
    )
    for cue in layout.cues:
        for events in cue_events(cue, layout.style):
            assert all(t0 < t1 for t0, t1, *_ in events)


def test_quantize_matches_ass_timestamps() -> None:
    for value in (0.0, 0.125, 0.126, 1.004, 59.999, 3600.0):
        assert quantize(value) == pytest.approx(round(value * 100) / 100)
    assert quantize(0.014) == 0.01
    assert quantize(0.016) == 0.02
