"""Burning captions into video and rendering stills."""

from __future__ import annotations

import io
import json
import threading
from pathlib import Path

import pytest

from aicaption_engine.ass import build_ass
from aicaption_engine.errors import CancelledError, InputError, RenderError
from aicaption_engine.events import Emitter
from aicaption_engine.ffmpeg import MediaInfo, probe_media, run_ffmpeg
from aicaption_engine.render import (
    RenderOptions,
    _audio_args,
    _container_args,
    _matte,
    _overlay_conversion,
    colour_matrix,
    is_full_range,
    render_still,
    render_still_sequence,
    render_video,
)


@pytest.fixture(scope="session")
def emoji_font(fontbook) -> str:
    return str(fontbook.emoji().path)


def test_encoder_args() -> None:
    assert RenderOptions().encoder_args() == ["-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p"]
    assert "-profile:v" in RenderOptions(codec="prores").encoder_args()
    assert "-tag:v" in RenderOptions(codec="h265").encoder_args()
    with pytest.raises(RenderError) as info:
        RenderOptions(codec="av1").encoder_args()
    assert "h264" in info.value.details["available"]


def test_preview_scale() -> None:
    assert RenderOptions().scale_filter() == ""
    assert RenderOptions().output_size(1920, 1080) == (1920, 1080)
    half = RenderOptions(scale=0.5)
    assert half.scale_filter() == "scale=trunc(iw*0.5/2)*2:trunc(ih*0.5/2)*2"
    assert half.output_size(1920, 1080) == (960, 540)
    assert RenderOptions(scale=1 / 3).output_size(1920, 1080) == (640, 360)
    assert RenderOptions(scale=1 / 3).output_size(1080, 1920) == (360, 640)
    assert RenderOptions(scale=0.5).output_size(None, None) == (None, None)
    for bad in (0.0, -0.5, 1.5):
        with pytest.raises(RenderError):
            RenderOptions(scale=bad).scale_filter()


def test_colour_matrix() -> None:
    assert colour_matrix("bt709", 480) == "bt709"
    assert colour_matrix("ITU601", 1080) == "bt601"
    assert colour_matrix("smpte170m", 1080) == "smpte170m"
    assert colour_matrix("bt2020nc", 1080) == "bt2020nc"
    assert colour_matrix(None, 1080) == "bt709"
    assert colour_matrix(None, 576) == "bt601"
    assert colour_matrix("something-else", 1080) == "bt709"
    assert is_full_range(MediaInfo(path="x", pix_fmt="yuvj420p"))
    assert is_full_range(MediaInfo(path="x", color_range="pc"))
    assert not is_full_range(MediaInfo(path="x", pix_fmt="yuv420p", color_range="tv"))


def test_overlay_conversion() -> None:
    hd = MediaInfo(path="x", width=1920, height=1080)
    assert "out_color_matrix=bt709:out_range=tv" in _overlay_conversion(hd)
    sd = MediaInfo(path="x", width=640, height=480)
    assert "out_color_matrix=bt601:out_range=tv" in _overlay_conversion(sd)
    named = MediaInfo(path="x", width=640, height=480, color_space="smpte170m")
    assert "out_color_matrix=smpte170m" in _overlay_conversion(named)
    full = MediaInfo(path="x", width=1920, height=1080, pix_fmt="yuvj420p")
    assert "out_range=pc" in _overlay_conversion(full)
    tagged = MediaInfo(path="x", width=1920, height=1080, pix_fmt="yuv420p", color_range="pc")
    assert "out_range=pc" in _overlay_conversion(tagged)
    assert _overlay_conversion(hd).endswith("format=yuva420p")


def test_audio_args() -> None:
    aac = MediaInfo(path="x", has_audio=True, audio_codec="aac")
    pcm = MediaInfo(path="x", has_audio=True, audio_codec="pcm_s16le")
    silent = MediaInfo(path="x", has_audio=False)
    assert _audio_args(RenderOptions(audio="auto"), aac) == ["-map", "0:a?", "-c:a", "copy"]
    assert _audio_args(RenderOptions(audio="copy"), pcm) == ["-map", "0:a?", "-c:a", "copy"]
    assert _audio_args(RenderOptions(audio="auto"), pcm) == ["-map", "0:a?", "-c:a", "aac", "-b:a", "192k"]
    assert _audio_args(RenderOptions(audio="aac", audio_bitrate="96k"), aac)[-1] == "96k"
    assert _audio_args(RenderOptions(audio="none"), aac) == ["-an"]
    assert _audio_args(RenderOptions(), silent) == ["-an"]


def test_container_args(tmp_path) -> None:
    assert _container_args(tmp_path / "a.mp4", RenderOptions()) == ["-movflags", "+faststart"]
    assert _container_args(tmp_path / "a.MOV", RenderOptions()) == ["-movflags", "+faststart"]
    assert _container_args(tmp_path / "a.mkv", RenderOptions()) == []
    assert _container_args(tmp_path / "a.mp4", RenderOptions(faststart=False)) == []


def test_matte(tmp_path) -> None:
    import numpy as np
    from PIL import Image

    black = np.zeros((2, 2, 3), np.uint8)
    white = np.full((2, 2, 3), 255, np.uint8)
    black[0, 0] = white[0, 0] = (255, 0, 0)  # opaque red
    black[0, 1] = (128, 0, 0)  # half transparent red
    white[0, 1] = (255, 127, 127)
    Image.fromarray(black).save(tmp_path / "b.png")
    Image.fromarray(white).save(tmp_path / "w.png")
    assert _matte(tmp_path / "b.png", tmp_path / "w.png", tmp_path / "out.png")
    out = np.asarray(Image.open(tmp_path / "out.png"))
    assert out.shape == (2, 2, 4)
    assert tuple(out[0, 0]) == (255, 0, 0, 255)
    assert tuple(out[0, 1]) == (255, 0, 0, 128)
    assert tuple(out[1, 1]) == (0, 0, 0, 0)


def _opaque_colours(image) -> set[tuple[int, int, int]]:
    import numpy as np

    pixels = np.asarray(image.convert("RGBA"))
    opaque = pixels[pixels[..., 3] == 255][:, :3]
    return {tuple(int(value) for value in colour) for colour in np.unique(opaque, axis=0)}


def test_render_still_transparent(tmp_path, transcript, make_layout, shared_dir, emoji_font, ffmpeg) -> None:
    from PIL import Image

    layout = make_layout(transcript, "hormozi", style={"emoji": True})
    ass = build_ass(layout)
    fonts = shared_dir / "fonts"
    target = tmp_path / "still.png"
    result = render_still(
        ass, layout, target, time=1.15, fonts_dir=fonts, emoji_font=emoji_font, ffmpeg=ffmpeg, transparent=True
    )
    assert result["transparent"] is True
    image = Image.open(target)
    assert image.mode == "RGBA" and image.size == (1920, 1080)
    assert image.getpixel((0, 0))[3] == 0
    assert image.getpixel((1919, 1079))[3] == 0
    assert image.getchannel("A").getbbox() is not None
    opaque = _opaque_colours(image)
    assert (255, 255, 255) in opaque  # caption text, not 235
    assert (255, 230, 0) in opaque  # emphasised word
    assert (25, 240, 255) in opaque  # the word being spoken
    assert (0, 0, 0) in opaque  # its outline, not 16

    # Outside every cue nothing is drawn at all.
    blank = tmp_path / "blank.png"
    render_still(ass, layout, blank, time=6.5, fonts_dir=fonts, emoji_font=emoji_font, ffmpeg=ffmpeg, transparent=True)
    assert Image.open(blank).getchannel("A").getbbox() is None


def test_render_still_background(tmp_path, transcript, make_layout, shared_dir, ffmpeg) -> None:
    from PIL import Image

    layout = make_layout(transcript, "hormozi")
    target = tmp_path / "still.png"
    result = render_still(
        ass := build_ass(layout),
        layout,
        target,
        time=1.15,
        fonts_dir=shared_dir / "fonts",
        ffmpeg=ffmpeg,
        background="#336699",
    )
    assert result["transparent"] is False
    image = Image.open(target)
    assert image.size == (1920, 1080)
    assert image.getpixel((5, 5))[:3] == pytest.approx((0x33, 0x66, 0x99), abs=2)
    # The word being spoken at 1.15 s is drawn in the active colour.
    import numpy as np

    cue = next(cue for cue in layout.cues if cue.start <= 1.15 < cue.end)
    word = next(word for word in cue.words if word.start <= 1.15 < word.active_end)
    pixels = np.asarray(image.convert("RGB")).astype(int)
    crop = pixels[
        round(word.baseline - word.ascent) : round(word.baseline + word.descent),
        round(word.cx + word.ink_left) : round(word.cx + word.ink_right),
    ]
    active = (np.abs(crop - np.array([0x19, 0xF0, 0xFF])) <= 2).all(axis=2)
    assert active.sum() > 500


def test_render_still_from_video(tmp_path, sample_video, transcript, make_layout, shared_dir, ffmpeg) -> None:
    from PIL import Image, ImageChops

    layout = make_layout(transcript, "hormozi", width=320, height=180)
    target = tmp_path / "frame.png"
    raw = tmp_path / "raw.png"
    run_ffmpeg(ffmpeg, ["-ss", "1.15", "-i", str(sample_video), "-frames:v", "1", "-update", "1", str(raw)])
    render_still(
        build_ass(layout),
        layout,
        target,
        time=1.15,
        input_path=sample_video,
        fonts_dir=shared_dir / "fonts",
        ffmpeg=ffmpeg,
    )
    captioned = Image.open(target).convert("RGB")
    assert captioned.size == (320, 180)
    difference = ImageChops.difference(captioned, Image.open(raw).convert("RGB"))
    box = difference.getbbox()
    assert box is not None
    assert box[1] > 180 * 0.6  # the captions are in the lower part of the frame


def test_render_still_sequence(tmp_path, transcript, make_layout, shared_dir, emoji_font, ffmpeg) -> None:
    from PIL import Image

    layout = make_layout(transcript, "bounce", style={"emoji": True}, width=640, height=360)
    seen: list[tuple[int, float]] = []
    times = [0.1, 1.15, 2.0]
    outputs = render_still_sequence(
        build_ass(layout),
        layout,
        tmp_path / "seq",
        times=times,
        fonts_dir=shared_dir / "fonts",
        emoji_font=emoji_font,
        ffmpeg=ffmpeg,
        background="#336699",
        on_frame=lambda index, time: seen.append((index, time)),
    )
    assert seen == list(enumerate(times))
    assert len(outputs) == 3
    assert [Path(path).name for path in outputs] == ["frame_0000.png", "frame_0001.png", "frame_0002.png"]
    images = [Image.open(path) for path in outputs]
    assert all(image.size == (640, 360) for image in images)
    assert len({Path(path).read_bytes() for path in outputs}) == 3
    assert images[1].getpixel((5, 5))[:3] == pytest.approx((0x33, 0x66, 0x99), abs=2)


def test_render_video(tmp_path, sample_video, transcript, make_layout, shared_dir, emoji_font, ffmpeg) -> None:
    layout = make_layout(transcript, "hormozi", style={"emoji": True}, width=320, height=180)
    target = tmp_path / "out.mp4"
    out, err = io.StringIO(), io.StringIO()
    emitter = Emitter(stream=out, err_stream=err)
    result = render_video(
        sample_video,
        target,
        build_ass(layout),
        layout,
        fonts_dir=shared_dir / "fonts",
        emoji_font=emoji_font,
        options=RenderOptions(preset="veryfast"),
        ffmpeg=ffmpeg,
        emitter=emitter,
    )
    assert result["width"] == 320 and result["height"] == 180
    assert result["cues"] == len(layout.cues)
    assert result["emojiSprites"] >= 1
    assert result["codec"] == "h264"
    assert "emoji overlay" in err.getvalue()
    info = probe_media(target)
    assert info.has_video and info.has_audio
    assert info.duration == pytest.approx(2.0, abs=0.1)
    events = [json.loads(line) for line in out.getvalue().splitlines()]
    assert events[-1]["progress"] == 1.0
    assert {event["stage"] for event in events} == {"render"}


def test_render_video_preview_scale(tmp_path, sample_video, transcript, make_layout, shared_dir, emoji_font, ffmpeg) -> None:
    layout = make_layout(transcript, "hormozi", style={"emoji": True}, width=320, height=180)
    target = tmp_path / "preview.mp4"
    result = render_video(
        sample_video,
        target,
        build_ass(layout),
        layout,
        fonts_dir=shared_dir / "fonts",
        emoji_font=emoji_font,
        options=RenderOptions(preset="ultrafast", scale=0.5),
        ffmpeg=ffmpeg,
    )
    assert (result["width"], result["height"]) == (160, 90)
    info = probe_media(target)
    assert (info.width, info.height) == (160, 90)
    assert info.duration == pytest.approx(2.0, abs=0.1)

    plain = make_layout(transcript, "minimal", width=320, height=180)
    target = tmp_path / "preview_plain.mp4"
    result = render_video(
        sample_video,
        target,
        build_ass(plain),
        plain,
        fonts_dir=shared_dir / "fonts",
        options=RenderOptions(preset="ultrafast", scale=0.5),
        ffmpeg=ffmpeg,
    )
    assert (result["width"], result["height"]) == (160, 90)
    assert (probe_media(target).width, probe_media(target).height) == (160, 90)


def test_render_video_without_emoji(tmp_path, sample_video, transcript, make_layout, shared_dir, emoji_font, ffmpeg) -> None:
    layout = make_layout(transcript, "minimal", width=320, height=180)
    target = tmp_path / "out.mp4"
    result = render_video(
        sample_video,
        target,
        build_ass(layout),
        layout,
        fonts_dir=shared_dir / "fonts",
        emoji_font=emoji_font,
        options=RenderOptions(preset="ultrafast", audio="none"),
        ffmpeg=ffmpeg,
    )
    assert result["emojiSprites"] == 0
    info = probe_media(target)
    assert info.has_video and not info.has_audio


def test_render_video_rejects_bad_input(tmp_path, sample_video, sample_audio, transcript, make_layout, shared_dir, ffmpeg) -> None:
    layout = make_layout(transcript, "hormozi", width=320, height=180)
    ass = build_ass(layout)
    common = {"fonts_dir": shared_dir / "fonts", "ffmpeg": ffmpeg}
    with pytest.raises(InputError):
        render_video(tmp_path / "nope.mp4", tmp_path / "out.mp4", ass, layout, **common)
    with pytest.raises(InputError):
        render_video(sample_audio, tmp_path / "out.mp4", ass, layout, **common)
    with pytest.raises(RenderError):
        wrong_size = make_layout(transcript, "hormozi", width=1920, height=1080)
        render_video(sample_video, tmp_path / "out.mp4", build_ass(wrong_size), wrong_size, **common)


def test_render_video_cancel(tmp_path, sample_video, transcript, make_layout, shared_dir, ffmpeg) -> None:
    layout = make_layout(transcript, "hormozi", width=320, height=180)
    cancel = threading.Event()
    cancel.set()
    with pytest.raises(CancelledError):
        render_video(
            sample_video,
            tmp_path / "out.mp4",
            build_ass(layout),
            layout,
            fonts_dir=shared_dir / "fonts",
            options=RenderOptions(preset="ultrafast"),
            ffmpeg=ffmpeg,
            cancel=cancel,
        )


def test_render_video_keeps_work_dir(tmp_path, sample_video, transcript, make_layout, shared_dir, ffmpeg) -> None:
    layout = make_layout(transcript, "hormozi", width=320, height=180)
    work = tmp_path / "work"
    render_video(
        sample_video,
        tmp_path / "out.mp4",
        build_ass(layout),
        layout,
        fonts_dir=shared_dir / "fonts",
        options=RenderOptions(preset="ultrafast"),
        ffmpeg=ffmpeg,
        work_dir=work,
    )
    assert (work / "captions.ass").is_file()
