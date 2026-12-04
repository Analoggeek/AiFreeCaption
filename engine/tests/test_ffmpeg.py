"""FFmpeg discovery, media probing and process handling."""

from __future__ import annotations

import threading
from pathlib import Path

import pytest

from aicaption_engine.errors import CancelledError, InputError, RenderError
from aicaption_engine.ffmpeg import (
    MediaInfo,
    escape_filter_path,
    ffmpeg_encoders,
    ffmpeg_version,
    find_ffmpeg,
    probe_media,
    run_ffmpeg,
)


def test_find_ffmpeg(ffmpeg, monkeypatch) -> None:
    monkeypatch.delenv("AICAPTION_FFMPEG", raising=False)
    assert Path(ffmpeg).is_file()
    assert find_ffmpeg(ffmpeg) == ffmpeg
    assert find_ffmpeg() == ffmpeg
    # A wrong explicit path is skipped, not fatal.
    assert find_ffmpeg("/definitely/not/ffmpeg") == ffmpeg
    monkeypatch.setenv("AICAPTION_FFMPEG", ffmpeg)
    assert find_ffmpeg() == ffmpeg


def test_version_and_encoders(ffmpeg) -> None:
    assert "ffmpeg" in ffmpeg_version(ffmpeg).lower()
    encoders = ffmpeg_encoders(ffmpeg)
    assert {"libx264", "aac", "prores"} <= encoders


def test_escape_filter_path() -> None:
    assert escape_filter_path("/tmp/a.ass") == "'/tmp/a.ass'"
    assert escape_filter_path("C:\\x\\y.ass") == "'C\\:/x/y.ass'"
    assert escape_filter_path("/a,b/c.ass") == "'/a\\,b/c.ass'"
    assert escape_filter_path("/it's.ass") == "'/it\\'s.ass'"


def test_probe_missing_and_invalid(tmp_path) -> None:
    with pytest.raises(InputError):
        probe_media(tmp_path / "nope.mp4")
    text = tmp_path / "notes.txt"
    text.write_text("not media", encoding="utf-8")
    with pytest.raises(InputError):
        probe_media(text)


def test_probe_video(sample_video) -> None:
    info = probe_media(sample_video)
    assert info.has_video and info.has_audio
    assert (info.width, info.height) == (320, 180)
    assert info.fps == pytest.approx(25.0, abs=0.01)
    assert info.video_codec == "h264"
    assert info.audio_codec == "aac"
    assert info.duration == pytest.approx(2.0, abs=0.1)
    assert info.size_bytes == sample_video.stat().st_size
    data = info.to_dict()
    assert data["width"] == 320 and data["hasAudio"] is True
    assert data["path"] == str(sample_video)


def test_probe_reports_colour(ffmpeg, tmp_path) -> None:
    tagged = tmp_path / "tagged.mp4"
    run_ffmpeg(
        ffmpeg,
        [
            "-f", "lavfi", "-i", "testsrc=size=64x64:rate=25", "-t", "0.2",
            "-vf", "format=yuvj420p",
            "-c:v", "libx264", "-pix_fmt", "yuvj420p", str(tagged),
        ],
    )
    info = probe_media(tagged)
    assert info.color_range == "pc"
    assert info.pix_fmt == "yuvj420p"


def test_probe_audio_only(sample_audio) -> None:
    info = probe_media(sample_audio)
    assert not info.has_video and info.has_audio
    assert info.width is None and info.height is None
    assert info.duration == pytest.approx(1.0, abs=0.1)


def test_run_ffmpeg_progress(ffmpeg, tmp_path) -> None:
    seen: list[float] = []
    target = tmp_path / "tiny.mp4"
    run_ffmpeg(
        ffmpeg,
        ["-f", "lavfi", "-i", "testsrc=size=64x64:rate=25", "-t", "1", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(target)],
        duration=1.0,
        on_progress=seen.append,
    )
    assert target.is_file()
    assert seen and seen[-1] == 1.0
    assert all(0.0 <= value <= 1.0 for value in seen)


def test_run_ffmpeg_failure(ffmpeg, tmp_path) -> None:
    with pytest.raises(RenderError) as info:
        run_ffmpeg(ffmpeg, ["-f", "lavfi", "-i", "no_such_source=1", str(tmp_path / "x.mp4")])
    assert "FFmpeg failed" in info.value.message


def test_run_ffmpeg_custom_error(ffmpeg, tmp_path) -> None:
    with pytest.raises(InputError):
        run_ffmpeg(
            ffmpeg,
            ["-f", "lavfi", "-i", "no_such_source=1", str(tmp_path / "x.mp4")],
            error_cls=InputError,
        )


def test_run_ffmpeg_cancel(ffmpeg, tmp_path) -> None:
    cancel = threading.Event()
    cancel.set()
    with pytest.raises(CancelledError):
        run_ffmpeg(
            ffmpeg,
            ["-f", "lavfi", "-i", "testsrc=size=64x64:rate=25", "-t", "5", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(tmp_path / "x.mp4")],
            cancel=cancel,
        )


def test_run_ffmpeg_stdin_frames(ffmpeg, tmp_path) -> None:
    frames = [bytes([index * 20 % 256, 0, 0, 255]) * (16 * 16) for index in range(10)]
    target = tmp_path / "raw.mp4"
    run_ffmpeg(
        ffmpeg,
        [
            "-f", "rawvideo", "-pix_fmt", "rgba", "-s", "16x16", "-framerate", "10", "-i", "pipe:0",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", str(target),
        ],
        stdin_frames=frames,
    )
    info = probe_media(target)
    assert (info.width, info.height) == (16, 16)
    assert info.duration == pytest.approx(1.0, abs=0.1)


def test_media_info_defaults() -> None:
    data = MediaInfo(path="x").to_dict()
    assert data["duration"] is None and data["hasVideo"] is False
    assert set(data) == {
        "path", "duration", "width", "height", "fps", "videoCodec", "pixFmt", "colorSpace",
        "colorRange", "audioCodec", "sampleRate", "channels", "sizeBytes", "container",
        "hasVideo", "hasAudio",
    }
