"""Pixel-accurate layout: positions, fitting, anchors, windows."""

from __future__ import annotations

import pytest

from aicaption_engine.layout import EMOJI_ADVANCE, EMOJI_GAP, EMOJI_TOP, cue_windows

WIDTH, HEIGHT = 1920, 1080


def _line_words(cue, line: int):
    return [word for word in cue.words if word.line == line]


def test_words_are_centred_and_ordered(transcript, make_layout) -> None:
    layout = make_layout(transcript, "hormozi")
    assert layout.width == WIDTH and layout.height == HEIGHT
    assert layout.scale == 1.0
    for cue in layout.cues:
        for line in range(cue.line_count):
            words = _line_words(cue, line)
            left = words[0].cx - words[0].width / 2
            right = words[-1].cx + words[-1].width / 2
            assert (left + right) / 2 == pytest.approx(WIDTH * 0.5, abs=0.5)
            for previous, current in zip(words, words[1:]):
                assert (current.cx - current.width / 2) > (previous.cx + previous.width / 2)


def test_word_indices_are_continuous_per_cue(transcript, make_layout) -> None:
    layout = make_layout(transcript, "karaoke")
    for cue in layout.cues:
        assert [word.index for word in cue.words] == list(range(len(cue.words)))
        assert [word.line for word in cue.words] == sorted(word.line for word in cue.words)
        assert cue.lines == [
            " ".join(word.text for word in cue.words if word.line == line)
            for line in range(cue.line_count)
        ]


def test_words_never_overlap_at_rest(transcript, library, make_layout) -> None:
    for preset in library.ids():
        layout = make_layout(transcript, preset, style={"emoji": True})
        for cue in layout.cues:
            for line in range(cue.line_count):
                words = _line_words(cue, line)
                for previous, current in zip(words, words[1:]):
                    right = previous.cx + previous.extent_right
                    left = current.cx - current.extent_left
                    assert left - right > 0, (preset, previous.text, current.text)


def _span(cue, line: int) -> float:
    words = _line_words(cue, line)
    return (words[-1].cx + words[-1].width / 2) - (words[0].cx - words[0].width / 2)


def test_line_fits_and_shrinks_when_needed(transcript, make_layout) -> None:
    # A square frame leaves far less room for a 92 px caption than 16:9 does.
    layout = make_layout(
        transcript,
        "hormozi",
        grouping={"maxWords": 12, "maxChars": 60, "maxLines": 2},
        width=1080,
        height=1080,
    )
    limit = layout.style.max_width / 100 * 1080
    pad = (layout.style.outline + layout.style.shadow) * layout.scale
    frame_limit = 1080 - 2 * pad
    assert any(cue.em < layout.em for cue in layout.cues), "a long line should have been shrunk"
    for cue in layout.cues:
        for line in range(cue.line_count):
            span = _span(cue, line)
            assert span <= frame_limit + 1, "nothing may run off the frame"
            if cue.em > layout.em * 0.55 + 1e-6:
                assert span <= limit + 1
        assert cue.em <= layout.em + 1e-6
        if cue.em < layout.em * 0.55 - 1e-6:
            # The only reason to go below the legibility floor is the frame.
            assert max(_span(cue, line) for line in range(cue.line_count)) == pytest.approx(
                frame_limit, abs=1.0
            )


def test_shrink_stops_at_the_floor(transcript, make_layout) -> None:
    layout = make_layout(
        transcript,
        "hormozi",
        style={"maxWidth": 40},
        grouping={"maxWords": 12, "maxChars": 60, "maxLines": 2},
    )
    shrunk = [cue for cue in layout.cues if cue.em < layout.em - 1e-6]
    assert shrunk
    assert all(cue.em >= layout.em * 0.55 - 1e-6 for cue in shrunk)
    assert any(cue.em == pytest.approx(layout.em * 0.55) for cue in shrunk)
    assert all(_span(cue, line) < WIDTH for cue in layout.cues for line in range(cue.line_count))


def test_portrait_frames_scale_by_their_short_side(transcript, make_layout) -> None:
    landscape = make_layout(transcript, "hormozi", width=1920, height=1080)
    portrait = make_layout(transcript, "hormozi", width=1080, height=1920)
    square = make_layout(transcript, "hormozi", width=1080, height=1080)
    assert portrait.scale == 1.0
    assert square.scale == 1.0
    assert portrait.em == landscape.em
    for cue in portrait.cues:
        for line in range(cue.line_count):
            assert _span(cue, line) <= 1080


def test_multi_line_pitch_keeps_lines_apart(transcript, make_layout) -> None:
    layout = make_layout(
        transcript, "karaoke", grouping={"maxWords": 8, "maxChars": 24, "maxLines": 2}
    )
    assert any(cue.line_count == 2 for cue in layout.cues)
    for cue in layout.cues:
        if cue.line_count < 2:
            continue
        first = _line_words(cue, 0)[0]
        second = _line_words(cue, 1)[0]
        assert second.baseline > first.baseline  # later lines sit lower (y grows down)
        assert second.baseline - first.baseline >= cue.ink_ascent + cue.ink_descent
        assert all(word.baseline == first.baseline for word in _line_words(cue, 0))
        assert all(word.baseline == second.baseline for word in _line_words(cue, 1))


def test_anchors(transcript, make_layout) -> None:
    bottom = make_layout(transcript, "hormozi", style={"anchor": "bottom", "y": 14})
    top = make_layout(transcript, "hormozi", style={"anchor": "top", "y": 14})
    middle = make_layout(transcript, "hormozi", style={"anchor": "middle", "y": 50})
    assert bottom.cues[0].words[0].baseline > HEIGHT * 0.8
    assert top.cues[0].words[0].baseline < HEIGHT * 0.3
    assert middle.cues[0].words[0].baseline == pytest.approx(HEIGHT * 0.5, abs=60)
    # Every cue of a layout shares the same baseline when it has one line.
    assert len({round(cue.words[0].baseline, 3) for cue in bottom.cues}) == 1


def test_scale_follows_the_frame(transcript, make_layout) -> None:
    big = make_layout(transcript, "hormozi")
    small = make_layout(transcript, "hormozi", width=960, height=540)
    assert big.scale == 1.0
    assert small.scale == 0.5
    assert small.em == pytest.approx(big.em / 2, rel=1e-6)
    assert small.cues[0].words[0].cx == pytest.approx(big.cues[0].words[0].cx / 2, abs=0.01)
    assert small.cues[0].words[0].baseline == pytest.approx(big.cues[0].words[0].baseline / 2, abs=0.01)


def test_emoji_room_is_reserved(transcript, make_layout) -> None:
    layout = make_layout(transcript, "hormozi", style={"emoji": True})
    cue = next(cue for cue in layout.cues if any(word.emoji for word in cue.words))
    word = next(word for word in cue.words if word.emoji)
    assert word.emoji_left == pytest.approx(word.cx + word.width / 2 + EMOJI_GAP * cue.em, abs=0.01)
    assert word.emoji_top == pytest.approx(word.baseline - EMOJI_TOP * 1.174 * cue.em, abs=0.01)
    assert word.emoji_size == cue.em
    assert word.extent_right == pytest.approx(
        word.width / 2 + (EMOJI_ADVANCE + EMOJI_GAP) * cue.em, abs=0.01
    )
    assert word.extent_right > word.width / 2


def test_emoji_off_leaves_no_room(transcript, make_layout) -> None:
    layout = make_layout(transcript, "hormozi", style={"emoji": False})
    assert all(not word.emoji and word.emoji_left is None for cue in layout.cues for word in cue.words)


def test_rtl_language_orders_words_right_to_left(library, fontbook, make_cues) -> None:
    from aicaption_engine.layout import layout_cues

    transcript = {
        "language": "ar",
        "duration": 2.0,
        "segments": [
            {
                "start": 0.0,
                "end": 2.0,
                "text": "مرحبا بالعالم",
                "words": [
                    {"text": "مرحبا", "start": 0.0, "end": 0.8},
                    {"text": "بالعالم", "start": 0.8, "end": 1.6},
                ],
            }
        ],
    }
    style = library.resolve_style("hormozi")
    cues = make_cues(transcript, "hormozi", language="ar")
    layout = layout_cues(cues, style, fontbook, WIDTH, HEIGHT, language="ar", duration=2.0)
    assert layout.rtl
    assert layout.script == "arabic"
    assert layout.font.id.startswith("tajawal")
    first, second = layout.cues[0].words
    assert first.cx > second.cx
    assert all(word.rtl for word in layout.cues[0].words)


def test_system_font_scripts_are_native(library, fontbook, make_cues) -> None:
    from aicaption_engine.layout import layout_cues

    transcript = {
        "language": "ja",
        "duration": 1.0,
        "segments": [
            {
                "start": 0.0,
                "end": 1.0,
                "text": "こんにちは",
                "words": [{"text": "こんにちは", "start": 0.0, "end": 1.0}],
            }
        ],
    }
    cues = make_cues(transcript, None, language="ja")
    layout = layout_cues(cues, library.default_style, fontbook, WIDTH, HEIGHT, language="ja", duration=1.0)
    assert layout.native
    assert layout.script == "cjk"


def test_active_window_follows_the_next_word(transcript, make_layout) -> None:
    layout = make_layout(transcript, "hormozi")
    for cue in layout.cues:
        for previous, current in zip(cue.words, cue.words[1:]):
            if current.start - previous.end < 0.6:
                assert previous.active_end == pytest.approx(max(previous.end, current.start))
        assert cue.words[-1].active_end == pytest.approx(cue.end)


def test_uppercase_only_for_cased_scripts(library, fontbook, make_cues) -> None:
    from aicaption_engine.layout import display_text, layout_cues

    style = library.resolve_style("hormozi", {"uppercase": True})
    assert display_text(" hello ", style, "latin") == "HELLO"
    assert display_text("नमस्ते", style, "devanagari") == "नमस्ते"

    transcript = {
        "language": "hi",
        "duration": 1.0,
        "segments": [
            {
                "start": 0.0,
                "end": 1.0,
                "text": "नमस्ते दुनिया",
                "words": [
                    {"text": "नमस्ते", "start": 0.0, "end": 0.5},
                    {"text": "दुनिया", "start": 0.5, "end": 1.0},
                ],
            }
        ],
    }
    cues = make_cues(transcript, "devanagari-bold", language="hi")
    layout = layout_cues(cues, style, fontbook, WIDTH, HEIGHT, language="hi", duration=1.0)
    assert layout.script == "devanagari"
    assert layout.font.id in ("poppins-black", "baloo-2-extra-bold")
    assert [word.text for word in layout.cues[0].words] == ["नमस्ते", "दुनिया"]


def test_cue_windows_bridge_small_gaps() -> None:
    cues = [
        {"start": 0.0, "end": 0.5},
        {"start": 0.6, "end": 1.2},
        {"start": 3.0, "end": 3.1},
    ]
    windows = cue_windows(cues)
    assert windows[0] == (0.0, 0.6)  # gap of 0.1 s is bridged
    assert windows[1] == (0.6, 1.2)
    assert windows[2][1] - windows[2][0] >= 0.35  # a very short cue is held a little
    assert windows[2][1] <= 3.0 + 0.35


def test_cue_windows_never_overlap() -> None:
    cues = [{"start": 0.0, "end": 0.1}, {"start": 0.12, "end": 0.3}, {"start": 0.31, "end": 1.0}]
    windows = cue_windows(cues)
    for (_, end), (start, _) in zip(windows, windows[1:]):
        assert end <= start + 1e-9


def test_cue_windows_respect_duration() -> None:
    cues = [{"start": 2.0, "end": 4.7}]
    # The last cue is held for up to 0.2 s after its last word, but never past
    # the end of the media.
    assert cue_windows(cues, duration=5.0)[0][1] == 4.9
    assert cue_windows(cues, duration=4.8)[0][1] == 4.8
    # Without a known duration there is nothing to hold the cue back for.
    assert cue_windows(cues, duration=None)[0][1] == 4.7
    # A transcript whose last word already ends after the video is left alone.
    late = [{"start": 2.0, "end": 5.0}]
    assert cue_windows(late, duration=4.0)[0][1] == 5.0


def test_to_dict_is_json_ready(transcript, make_layout) -> None:
    import json

    layout = make_layout(transcript, "hormozi", style={"emoji": True})
    data = layout.to_dict()
    json.dumps(data)
    assert data["font"] == layout.font.id
    assert len(data["cues"]) == len(layout.cues)
    assert set(data["cues"][0]["words"][0]) >= {"text", "cx", "baseline", "width", "start", "end"}
