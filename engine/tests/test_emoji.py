"""Colour emoji sprites and the raw-RGBA band stream."""

from __future__ import annotations

import itertools

import pytest

from aicaption_engine.emoji import (
    APPEAR_DELAY,
    CueSprites,
    SpriteRenderer,
    SpriteTimeline,
    build_sprite_stream,
    compose_frame,
    cue_at,
    emoji_box,
)
from aicaption_engine.layout import EMOJI_BITMAP, EMOJI_TOP
from aicaption_engine.motion import cue_events, cue_window, emoji_offset, evaluate, word_appear_time

MONEY = "\U0001f4b0"


@pytest.fixture(scope="session")
def emoji_font(shared_dir, fontbook) -> str:
    return str(fontbook.emoji().path)


@pytest.fixture(scope="session")
def renderer(emoji_font) -> SpriteRenderer:
    return SpriteRenderer(emoji_font)


@pytest.fixture
def emoji_layout(transcript, make_layout):
    return make_layout(transcript, "hormozi", style={"emoji": True})


def test_sprite_renderer(renderer) -> None:
    sprite = renderer.sprite(MONEY, 109)
    assert sprite is not None
    assert sprite.mode == "RGBA"
    assert sprite.size == (round(EMOJI_BITMAP[0] * 109), round(EMOJI_BITMAP[1] * 109))
    assert sprite.getbbox() is not None
    small = renderer.sprite(MONEY, 50)
    assert small is not None
    assert small.size[0] == round(sprite.width * 50 / 109)
    assert renderer.sprite(MONEY, 50) is small  # cached
    # Code points the bundled subset does not have are reported, not drawn.
    assert renderer.sprite("A", 50) is None
    assert renderer.sprite("", 50) is None
    colours = {pixel[:3] for pixel in small.getdata() if pixel[3] > 200}
    assert any(r > 150 and g > 100 and b < 120 for r, g, b in colours), "the money bag is yellow"


def test_emoji_box(emoji_layout) -> None:
    cue = next(cue for cue in emoji_layout.cues if any(word.emoji for word in cue.words))
    word = next(word for word in cue.words if word.emoji)
    left, top, size = emoji_box(word, 1.0, 0.0, False)
    assert left == pytest.approx(word.emoji_left)
    assert size == word.emoji_size
    expected_top = word.centre_y + (word.ascent - word.descent) / 2 - EMOJI_TOP * EMOJI_BITMAP[1] * size
    assert top == pytest.approx(expected_top)
    left, top, size = emoji_box(word, 1.25, 10.0, False)
    assert left == pytest.approx(word.emoji_left + 10.0 + word.width / 2 * 0.25)
    assert size == pytest.approx(word.emoji_size * 1.25)
    assert emoji_offset(word, 1.25, 10.0, False) == pytest.approx(10.0 + word.width / 2 * 0.25)
    assert emoji_offset(word, 1.25, 10.0, True) == pytest.approx(10.0 - word.width / 2 * 0.25)


def test_cue_sprites(emoji_layout, renderer) -> None:
    cue = next(cue for cue in emoji_layout.cues if any(word.emoji for word in cue.words))
    sprites = CueSprites(emoji_layout, renderer, cue)
    assert sprites
    start, end = cue_window(cue)
    assert (sprites.start, sprites.end) == (start, end)
    assert sprites.contains(start) and sprites.contains(end - 0.01)
    assert not sprites.contains(end) and not sprites.contains(start - 0.01)
    word = sprites.words[0]
    assert sprites.appear[word.index] == pytest.approx(
        word_appear_time(emoji_layout.style, cue, word) + APPEAR_DELAY
    )
    state = sprites.state(start + 0.5)
    assert state and state[0][0] == word.index
    assert sprites.state(start) == ()  # the emoji never shows before its word


def test_bounds_cover_every_frame(emoji_layout, renderer) -> None:
    for cue in emoji_layout.cues:
        sprites = CueSprites(emoji_layout, renderer, cue)
        if not sprites:
            continue
        box = sprites.bounds()
        assert box is not None
        by_index = {word.index: word for word in cue.words}
        steps = max(1, int((cue.end - cue.start) * 100))
        for step in range(steps + 1):
            time = cue.start + step / 100
            for index, scale, dx in sprites.state(time):
                word = by_index[index]
                left, top, size = emoji_box(word, scale, dx, emoji_layout.rtl)
                assert box[0] <= left + 1e-6 and box[1] <= top + 1e-6
                assert left + EMOJI_BITMAP[0] * size <= box[2] + 1e-6
                assert top + EMOJI_BITMAP[1] * size <= box[3] + 1e-6


def test_draw_returns_how_many_were_drawn(emoji_layout, renderer) -> None:
    from PIL import Image

    cue = next(cue for cue in emoji_layout.cues if any(word.emoji for word in cue.words))
    sprites = CueSprites(emoji_layout, renderer, cue)
    frame = Image.new("RGBA", (emoji_layout.width, emoji_layout.height), (0, 0, 0, 0))
    state = sprites.state(sprites.start + 0.5)
    assert sprites.draw(state, frame) == len(state)
    assert frame.getbbox() is not None
    assert sprites.draw((), frame) == 0


def test_compose_frame(emoji_layout, renderer, transcript, make_layout) -> None:
    cue = next(cue for cue in emoji_layout.cues if any(word.emoji for word in cue.words))
    frame = compose_frame(emoji_layout, renderer, cue.start + 0.3)
    assert frame is not None
    assert frame.size == (emoji_layout.width, emoji_layout.height)
    assert frame.mode == "RGBA"
    box = frame.getbbox()
    assert box is not None
    assert compose_frame(emoji_layout, renderer, -1.0) is None
    assert compose_frame(emoji_layout, renderer, 1e9) is None
    plain = make_layout(transcript, "hormozi", style={"emoji": False})
    assert compose_frame(plain, renderer, cue.start + 0.3) is None


def test_cue_at(emoji_layout) -> None:
    first = emoji_layout.cues[0]
    assert cue_at(emoji_layout, first.start) is first
    assert cue_at(emoji_layout, -1.0) is None
    assert cue_at(emoji_layout, 1e9) is None
    # Times are only known to the centisecond, like ASS timestamps, and
    # neighbouring cues share their boundary.
    assert cue_at(emoji_layout, first.end - 0.004) is first
    assert cue_at(emoji_layout, first.end) is not first


def test_sprite_stream(emoji_layout, emoji_font, transcript, make_layout) -> None:
    plain = make_layout(transcript, "hormozi", style={"emoji": False})
    assert build_sprite_stream(plain, emoji_font) is None
    stream = build_sprite_stream(emoji_layout, emoji_font, fps=30.0)
    assert stream is not None
    assert 0 <= stream.x and stream.x + stream.width <= emoji_layout.width
    assert 0 <= stream.y and stream.y + stream.height <= emoji_layout.height
    expected = sum(1 for cue in emoji_layout.cues if any(word.emoji for word in cue.words))
    assert stream.cues == stream.sprites == expected
    size = stream.width * stream.height * 4
    frames = list(itertools.islice(stream.frames(), 91))
    assert len(frames) == 91
    assert all(len(data) == size for data in frames)
    assert frames[0] == bytes(size)  # nothing is drawn before the first word
    assert any(data != bytes(size) for data in frames[1:])


def test_stream_band_covers_all_sprites(emoji_layout, emoji_font, renderer) -> None:
    stream = build_sprite_stream(emoji_layout, emoji_font, fps=30.0)
    assert stream is not None
    for cue in emoji_layout.cues:
        sprites = CueSprites(emoji_layout, renderer, cue)
        box = sprites.bounds()
        if box is None:
            continue
        assert stream.x <= box[0] and stream.y <= box[1]
        assert box[2] <= stream.x + stream.width and box[3] <= stream.y + stream.height


def test_timeline_bounded_and_endless(emoji_layout, emoji_font) -> None:
    stream = build_sprite_stream(emoji_layout, emoji_font, fps=30.0, duration=1.5)
    assert stream is not None
    timeline = stream.timeline
    assert len(timeline) == int(1.5 * 30) + 2
    direct = [timeline.frame(index) for index in range(len(timeline))]
    assert list(timeline) == direct
    assert all(len(data) == stream.width * stream.height * 4 for data in direct)

    endless = build_sprite_stream(emoji_layout, emoji_font, fps=30.0).timeline
    assert endless.total_frames is None
    with pytest.raises(TypeError):
        len(endless)
    first = list(itertools.islice(iter(endless), len(timeline)))
    assert first == direct  # an endless stream starts like a bounded one


def test_timeline_only_redraws_on_change(emoji_layout, emoji_font) -> None:
    """The band is rebuilt only when an emoji moves."""
    stream = build_sprite_stream(emoji_layout, emoji_font, fps=30.0, duration=1.5)
    assert stream is not None
    timeline = stream.timeline
    blank = bytes(stream.width * stream.height * 4)
    frames = list(timeline)
    assert frames[0] == blank  # nothing is drawn before the first emoji word
    assert frames[10] == blank
    assert timeline.frame(31) != timeline.frame(32)  # the word is popping
    assert timeline.frame(40) == timeline.frame(41)  # ... then holds still
    assert frames[40] is frames[41]  # the very same buffer is handed out again
    # The padding frames at the end are drawn too, not cut off.
    assert timeline.frame(len(timeline) - 1) != blank


def test_typed_animation_hides_the_emoji_until_its_word(transcript, make_layout, renderer) -> None:
    layout = make_layout(transcript, "typewriter", style={"emoji": True})
    cue = next(cue for cue in layout.cues if any(word.emoji for word in cue.words))
    sprites = CueSprites(layout, renderer, cue)
    word = sprites.words[0]
    assert sprites.state(sprites.start) == ()
    assert sprites.appear[word.index] == pytest.approx(word.start + APPEAR_DELAY, abs=0.011)
    assert sprites.state(sprites.appear[word.index]) != ()


def test_sprite_follows_the_word_motion(emoji_layout, renderer) -> None:
    cue = next(cue for cue in emoji_layout.cues if any(word.emoji for word in cue.words))
    sprites = CueSprites(emoji_layout, renderer, cue)
    word = sprites.words[0]
    events = cue_events(cue, emoji_layout.style)[word.index]
    peak = emoji_layout.style.animation_params["scale"]
    after = sprites.state(word.end + 0.2)[0]
    at_peak = sprites.state(word.start + 0.09)[0]
    assert after[1] == pytest.approx(1.0, abs=1e-3)
    assert at_peak[1] == pytest.approx(peak, abs=1e-3)
    assert after[2] < 0  # pushed left by the next word popping
    assert evaluate(events, word.start + 0.09)[0] == pytest.approx(at_peak[1])
    assert evaluate(events, word.end + 0.2)[1] == pytest.approx(after[2], abs=1e-3)
