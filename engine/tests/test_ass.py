"""ASS generation: document structure, per-word events, escaping."""

from __future__ import annotations

import re

import pytest

from aicaption_engine.ass import (
    ZERO_WIDTH_SPACE,
    Segment,
    ass_color,
    ass_matrix,
    ass_time,
    build_ass,
    escape_text,
    hex_to_rgb,
    inline_color,
    lerp_color,
)
from aicaption_engine.motion import cue_events, cue_window, pieces, quantize, word_appear_time

MOVE = re.compile(r"\\move\(([-\d.]+),([-\d.]+),([-\d.]+),([-\d.]+),0,(\d+)\)")


def parse_time(text: str) -> float:
    hours, minutes, rest = text.split(":")
    seconds, centis = rest.split(".")
    return int(hours) * 3600 + int(minutes) * 60 + int(seconds) + int(centis) / 100


def visible(text: str) -> str:
    """The caption text of an event, without its override blocks."""
    return re.sub(r"\{[^}]*\}", "", text)


def events(ass: str) -> list[dict]:
    found = []
    for line in ass.splitlines():
        if line.startswith("Dialogue:"):
            fields = line[len("Dialogue:") :].lstrip().split(",", 9)
            found.append(
                {
                    "layer": int(fields[0]),
                    "start": parse_time(fields[1]),
                    "end": parse_time(fields[2]),
                    "style": fields[3],
                    "text": fields[9],
                }
            )
    return found


def test_ass_time() -> None:
    assert ass_time(0) == "0:00:00.00"
    assert ass_time(1.5) == "0:00:01.50"
    assert ass_time(59.999) == "0:01:00.00"
    assert ass_time(3661.239) == "1:01:01.24"
    assert ass_time(-1) == "0:00:00.00"


def test_colours() -> None:
    assert hex_to_rgb("#19F0FF") == (0x19, 0xF0, 0xFF)
    assert ass_color((255, 0, 0)) == "&H000000FF"
    assert ass_color((255, 0, 0), 0.0) == "&HFF0000FF"
    assert ass_color((255, 0, 0), 0.5) == "&H800000FF"
    assert inline_color((0x19, 0xF0, 0xFF)) == "&HFFF019&"
    assert lerp_color((0, 0, 0), (255, 255, 255), 0.5) == (128, 128, 128)
    assert lerp_color((0, 0, 0), (255, 255, 255), 2) == (255, 255, 255)
    assert lerp_color((0, 0, 0), (255, 255, 255), -1) == (0, 0, 0)


def test_escape_text() -> None:
    assert escape_text("{a}") == "\\{a\\}"
    assert escape_text("A\\B") == "A\\" + ZERO_WIDTH_SPACE + "B"
    # A backslash must never be followed by something libass could read as a
    # tag: every one is followed by a zero-width space or an escaped brace.
    for text in ("A\\1B", "A\\N", "C:\\path", "{x}", "}{"):
        escaped = escape_text(text)
        for index, char in enumerate(escaped):
            if char == "\\":
                assert escaped[index + 1] in ("{", "}", ZERO_WIDTH_SPACE)
        assert escaped.count("{") == escaped.count("}")


def test_ass_matrix() -> None:
    assert ass_matrix("bt709", 1080) == "TV.709"
    assert ass_matrix("bt709", 480) == "TV.709"  # the video's own matrix wins
    assert ass_matrix("smpte170m", 1080) == "TV.601"
    assert ass_matrix("bt470bg", 1080) == "TV.601"
    assert ass_matrix("bt2020nc", 1080) == "TV.709"
    assert ass_matrix(None, 1080) == "TV.709"
    assert ass_matrix(None, 576) == "TV.601"
    assert ass_matrix("bt709", 1080, full_range=True) == "PC.709"
    assert ass_matrix(None, 480, full_range=True) == "PC.601"


def test_document_uses_the_video_matrix(transcript, make_layout) -> None:
    layout = make_layout(transcript, "hormozi")
    assert "YCbCr Matrix: TV.601" in build_ass(layout, matrix="smpte170m").splitlines()
    assert "YCbCr Matrix: PC.709" in build_ass(layout, full_range=True).splitlines()


def test_segment_properties() -> None:
    assert Segment(0, 1, 1.0, 1.0).layer == 1
    assert Segment(0, 1, 1.0, 1.25).layer == 2
    assert Segment(0, 1, 1.25, 1.0).layer == 2
    assert not Segment(0, 1, 1.0, 1.0).moving
    assert Segment(0, 1, 1.0, 1.0, dx_from=0, dx_to=5).moving
    assert Segment(0, 1, 1.0, 1.0, slide=True).moving


def test_document_structure(transcript, make_layout) -> None:
    layout = make_layout(transcript, "hormozi")
    lines = build_ass(layout, "Test").splitlines()
    assert lines[0] == "[Script Info]"
    assert "Title: Test" in lines
    assert "ScriptType: v4.00+" in lines
    assert "PlayResX: 1920" in lines and "PlayResY: 1080" in lines
    assert "WrapStyle: 2" in lines
    assert "ScaledBorderAndShadow: yes" in lines
    assert "YCbCr Matrix: TV.709" in lines
    assert lines.index("[V4+ Styles]") < lines.index("[Events]")
    style = next(line for line in lines if line.startswith("Style: Cap,"))
    fields = style.split(",")
    assert fields[1] == layout.family == "Montserrat Black"
    assert float(fields[2]) == pytest.approx(layout.font.ass_size(layout.em), abs=0.01)
    assert fields[3] == "&H00FFFFFF"  # opaque white
    assert fields[4] == "&H00FFF019"  # active colour, BGR order
    assert fields[7] == "0"  # Bold: the bundled face is already the weight
    assert fields[15] == "1"  # BorderStyle: outline + shadow
    assert float(fields[16]) == pytest.approx(layout.style.outline, abs=0.01)
    assert float(fields[17]) == pytest.approx(layout.style.shadow, abs=0.01)
    assert fields[18] == "2"  # bottom-centre alignment
    assert events("\n".join(lines))


def test_events_stay_inside_their_cue(transcript, library, make_layout) -> None:
    for preset in library.ids():
        layout = make_layout(transcript, preset, style={"emoji": True})
        windows = [cue_window(cue) for cue in layout.cues]
        for event in events(build_ass(layout)):
            assert event["end"] > event["start"]
            assert event["style"] == "Cap"
            assert any(
                start - 1e-9 <= event["start"] and event["end"] <= end + 1e-9
                for start, end in windows
            ), (preset, event)


def test_word_events_tile_without_overlap(transcript, make_layout) -> None:
    layout = make_layout(transcript, "bounce")
    found = events(build_ass(layout))
    for cue in layout.cues:
        start, end = cue_window(cue)
        by_text: dict[str, list[dict]] = {}
        for event in found:
            if event["layer"] >= 1 and start - 1e-9 <= event["start"] and event["end"] <= end + 1e-9:
                by_text.setdefault(visible(event["text"]), []).append(event)
        assert len(by_text) == len(cue.words)
        for text, items in by_text.items():
            items.sort(key=lambda item: item["start"])
            assert items[0]["start"] == pytest.approx(start, abs=0.011)
            assert items[-1]["end"] == pytest.approx(end, abs=0.011)
            for previous, current in zip(items, items[1:]):
                assert previous["end"] == pytest.approx(current["start"], abs=0.011), text


def test_pop_uses_move_and_scale(transcript, make_layout) -> None:
    layout = make_layout(transcript, "hormozi")
    found = events(build_ass(layout))
    rising = [event for event in found if "\\t(0,90,\\fscx125.00\\fscy125.00)" in event["text"]]
    falling = [event for event in found if "\\t(0,90,\\fscx100.00\\fscy100.00)" in event["text"]]
    holding = [
        event
        for event in found
        if "\\fscx125.00\\fscy125.00" in event["text"] and "\\t(" not in event["text"]
    ]
    assert rising and falling and holding
    for event in rising + falling:
        assert event["layer"] == 2  # scaled words are drawn above resting ones
        assert MOVE.search(event["text"])
    # A word can be pushed sideways while it holds its size.
    assert all(event["layer"] == 2 for event in holding)
    assert all("\\pos(" in event["text"] or "\\move(" in event["text"] for event in holding)
    resting = [
        event
        for event in found
        if "\\fscx100.00\\fscy100.00" in event["text"] and "\\pos(" in event["text"]
    ]
    assert resting
    assert all(event["layer"] == 1 for event in resting)
    # Neighbours are pushed sideways, so some events move without scaling.
    pushed = [
        event
        for event in found
        if "\\move(" in event["text"]
        and "\\fscx100.00\\fscy100.00" in event["text"]
        and "\\t(" not in event["text"]
    ]
    assert pushed
    for event in pushed[:5]:
        match = MOVE.search(event["text"])
        assert match and match.group(1) != match.group(3)


def test_anchor_tracks_the_ink_centre(transcript, make_layout) -> None:
    """Every event is placed exactly where the motion timeline says it is.

    ``\\an2`` pins the bottom of the line box to *y* and scales from there,
    so the anchor is the ink centre plus the line-box descent of the current
    scale; the horizontal centre stays at the word centre plus its push.
    """
    layout = make_layout(transcript, "hormozi")
    cue = layout.cues[0]
    word = cue.words[1]
    found = sorted(
        (event for event in events(build_ass(layout)) if visible(event["text"]) == "ARE"),
        key=lambda event: event["start"],
    )
    half = (word.ascent - word.descent) / 2
    descent = layout.font.win_descent * cue.em
    timeline = pieces(
        cue_events(cue, layout.style)[word.index],
        word_appear_time(layout.style, cue, word),
        quantize(cue.end),
    )
    assert len(found) == len(timeline) >= 3
    for event, piece in zip(found, timeline):
        x0 = word.cx + piece.dx_from
        y0 = word.centre_y + (half + descent) * piece.scale_from
        x1 = word.cx + piece.dx_to
        y1 = word.centre_y + (half + descent) * piece.scale_to
        if piece.moving:
            match = MOVE.search(event["text"])
            assert match, event["text"]
            assert [float(value) for value in match.groups()[:4]] == pytest.approx([x0, y0, x1, y1], abs=0.01)
            assert int(match.group(5)) == round((piece.end - piece.start) * 1000)
        else:
            match = re.search(r"\\pos\(([-\d.]+),([-\d.]+)\)", event["text"])
            assert match, event["text"]
            assert [float(match.group(1)), float(match.group(2))] == pytest.approx([x0, y0], abs=0.01)
    assert any(piece.scale_to > 1.2 for piece in timeline)  # the word really pops
    assert any(piece.dx_to != piece.dx_from for piece in timeline)  # and is pushed


def test_karaoke(transcript, make_layout) -> None:
    layout = make_layout(transcript, "karaoke")
    found = events(build_ass(layout))
    assert found
    assert all("\\kf" in event["text"] or "\\1a&H80&" in event["text"] for event in found)
    assert any("\\k0\\kf" in event["text"] for event in found)
    assert not any("\\move(" in event["text"] for event in found)


def test_typewriter_words_appear_late(transcript, make_layout) -> None:
    layout = make_layout(transcript, "typewriter")
    found = events(build_ass(layout))
    cue = layout.cues[0]
    start, end = cue_window(cue)
    inside = [event for event in found if start - 1e-9 <= event["start"] and event["end"] <= end + 1e-9]
    assert min(event["start"] for event in inside) == pytest.approx(start)
    starts = sorted({round(event["start"], 2) for event in inside})
    assert len(starts) == len(cue.words)


def test_glow_layers(transcript, make_layout) -> None:
    layout = make_layout(transcript, "neon")
    found = events(build_ass(layout))
    glow = [event for event in found if "\\blur" in event["text"]]
    assert glow
    assert all(event["layer"] == 0 for event in glow)
    assert all("\\1a&HFF&" in event["text"] for event in glow)
    assert {event["layer"] for event in found} == {0, 1}


def test_glow_lights_the_tube_not_the_fill(transcript, make_layout) -> None:
    """The fill keeps its colour; only the glow switches to the active colour."""
    layout = make_layout(transcript, "neon")
    style = layout.style
    found = events(build_ass(layout))
    fills = [event for event in found if "\\blur" not in event["text"]]
    glows = [event for event in found if "\\blur" in event["text"]]
    text = inline_color(hex_to_rgb(style.text_color))
    emphasis = inline_color(hex_to_rgb(style.emphasis_color))
    active = inline_color(hex_to_rgb(style.active_color))
    outline = inline_color(hex_to_rgb(style.outline_color))
    assert style.active_color != style.outline_color
    assert fills
    for event in fills:
        assert "\\1c" + text in event["text"] or "\\1c" + emphasis in event["text"]
        assert "\\t(" not in event["text"]  # no fill transition
    for event in glows:
        assert "\\3c" + outline in event["text"] or "\\3c" + active in event["text"]
    assert any("\\3c" + active in event["text"] for event in glows)
    assert any("\\t(" in event["text"] and "\\3c" + active in event["text"] for event in glows)


def test_box_events(transcript, make_layout) -> None:
    layout = make_layout(transcript, "boxed")
    found = events(build_ass(layout))
    boxes = [event for event in found if "\\p1" in event["text"]]
    assert boxes
    assert all(event["layer"] == 0 for event in boxes)
    assert all(event["text"].split("}", 1)[1].startswith("m ") for event in boxes)
    assert all("\\bord0\\shad0" in event["text"] for event in boxes)


def test_slide_enters_from_below(transcript, make_layout) -> None:
    layout = make_layout(transcript, "hormozi", style={"animation": "slide"})
    found = events(build_ass(layout))
    slides = [event for event in found if "\\move(" in event["text"]]
    assert slides
    for event in slides[:5]:
        match = MOVE.search(event["text"])
        assert match
        x0, y0, x1, y1 = (float(value) for value in match.groups()[:4])
        assert x0 == x1
        assert y0 > y1


def test_native_layout_is_one_event_per_line(library, fontbook, make_cues) -> None:
    from aicaption_engine.layout import layout_cues

    transcript = {
        "language": "ja",
        "duration": 2.0,
        "segments": [
            {
                "start": 0.0,
                "end": 2.0,
                "text": "こんにちは世界",
                "words": [
                    {"text": "こんにちは", "start": 0.0, "end": 1.0},
                    {"text": "世界", "start": 1.0, "end": 2.0},
                ],
            }
        ],
    }
    cues = make_cues(transcript, None, language="ja")
    layout = layout_cues(cues, library.default_style, fontbook, 1920, 1080, language="ja", duration=2.0)
    found = events(build_ass(layout))
    assert len(found) == layout.cues[0].line_count
    assert all(event["layer"] == 1 for event in found)
    assert not any("\\move(" in event["text"] for event in found)
    assert visible(found[0]["text"]) == "こんにちは世界"


def test_escaping_in_events(library, fontbook, make_cues) -> None:
    from aicaption_engine.layout import layout_cues

    transcript = {
        "language": "en",
        "duration": 2.0,
        "segments": [
            {
                "start": 0.0,
                "end": 2.0,
                "text": "{hi} a\\b",
                "words": [
                    {"text": "{hi}", "start": 0.0, "end": 0.8},
                    {"text": "a\\b", "start": 0.8, "end": 1.6},
                ],
            }
        ],
    }
    cues = make_cues(transcript, None)
    layout = layout_cues(cues, library.default_style, fontbook, 1920, 1080, language="en", duration=2.0)
    ass = build_ass(layout)
    assert "\\{HI\\}" in ass
    assert "A\\" + ZERO_WIDTH_SPACE + "B" in ass


def test_vertical_video(transcript, make_layout) -> None:
    layout = make_layout(transcript, "hormozi", width=720, height=1280)
    ass = build_ass(layout, "Vertical")
    assert "PlayResX: 720" in ass
    assert "PlayResY: 1280" in ass
    assert "YCbCr Matrix: TV.709" in ass
    small = make_layout(transcript, "hormozi", width=640, height=360)
    assert "YCbCr Matrix: TV.601" in build_ass(small)
