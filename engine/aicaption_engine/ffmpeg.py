"""FFmpeg discovery, media probing and process handling."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import threading
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path
from typing import Callable, Iterable, Sequence

from .errors import CancelledError, FFmpegNotFoundError, InputError, RenderError

CREATE_NO_WINDOW = 0x08000000  # Windows: do not flash a console window

# PyAV reports colour metadata as the raw FFmpeg enum values.
_AV_COLOR_SPACES = {
    1: "bt709",
    4: "fcc",
    5: "bt470bg",
    6: "smpte170m",
    7: "smpte240m",
    8: "ycgco",
    9: "bt2020nc",
    10: "bt2020c",
    11: "smpte2085",
    12: "chroma-derived-nc",
    13: "chroma-derived-c",
    14: "ictcp",
}
_AV_COLOR_RANGES = {1: "tv", 2: "pc", 3: "pc"}


def _colour_name(value: object, table: dict[int, str]) -> str | None:
    """Name of a colour enum value, or None when it is unspecified."""
    if value is None:
        return None
    if isinstance(value, int):
        return table.get(value)
    name = getattr(value, "name", None)  # enum on other PyAV versions
    return name.lower() if isinstance(name, str) else None


@dataclass
class MediaInfo:
    path: str
    duration: float | None = None
    width: int | None = None
    height: int | None = None
    fps: float | None = None
    video_codec: str | None = None
    pix_fmt: str | None = None
    color_space: str | None = None
    color_range: str | None = None
    audio_codec: str | None = None
    sample_rate: int | None = None
    channels: int | None = None
    size_bytes: int | None = None
    container: str | None = None
    has_video: bool = False
    has_audio: bool = False

    def to_dict(self) -> dict:
        return {
            "path": self.path,
            "duration": round(self.duration, 3) if self.duration else None,
            "width": self.width,
            "height": self.height,
            "fps": round(self.fps, 3) if self.fps else None,
            "videoCodec": self.video_codec,
            "pixFmt": self.pix_fmt,
            "colorSpace": self.color_space,
            "colorRange": self.color_range,
            "audioCodec": self.audio_codec,
            "sampleRate": self.sample_rate,
            "channels": self.channels,
            "sizeBytes": self.size_bytes,
            "container": self.container,
            "hasVideo": self.has_video,
            "hasAudio": self.has_audio,
        }


def find_ffmpeg(explicit: str | os.PathLike[str] | None = None) -> str:
    """Locate an FFmpeg binary that has libass.

    Search order: explicit path, ``AICAPTION_FFMPEG``, a binary shipped next to
    the engine (``ffmpeg``/``ffmpeg.exe`` in ``resources``), ``PATH``, and
    finally the wheel-bundled static build from ``imageio-ffmpeg``.
    """
    candidates: list[str] = []
    if explicit:
        candidates.append(str(explicit))
    env = os.environ.get("AICAPTION_FFMPEG")
    if env:
        candidates.append(env)
    here = Path(__file__).resolve().parent
    for base in (here, here.parent, Path(sys.executable).resolve().parent, getattr(sys, "_MEIPASS", "") or here):
        if not base:
            continue
        for name in ("ffmpeg.exe", "ffmpeg"):
            candidates.append(str(Path(base) / name))
            candidates.append(str(Path(base) / "resources" / name))
            candidates.append(str(Path(base) / "ffmpeg" / name))
    which = shutil.which("ffmpeg")
    if which:
        candidates.append(which)
    try:  # pragma: no cover - depends on the environment
        import imageio_ffmpeg

        candidates.append(imageio_ffmpeg.get_ffmpeg_exe())
    except Exception:
        pass

    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            return candidate
    raise FFmpegNotFoundError(
        "FFmpeg was not found. Install it, or set AICAPTION_FFMPEG to its path.",
        details={"searched": candidates[:8]},
    )


def ffmpeg_version(binary: str) -> str:
    try:
        result = subprocess.run(
            [binary, "-hide_banner", "-version"],
            capture_output=True,
            text=True,
            timeout=20,
            creationflags=CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
    except (OSError, subprocess.SubprocessError) as exc:  # pragma: no cover
        raise FFmpegNotFoundError(f"Could not run FFmpeg: {exc}") from exc
    first = (result.stdout or result.stderr).splitlines()
    return first[0].strip() if first else "unknown"


def ffmpeg_encoders(binary: str) -> set[str]:
    try:
        result = subprocess.run(
            [binary, "-hide_banner", "-encoders"],
            capture_output=True,
            text=True,
            timeout=30,
            creationflags=CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
    except (OSError, subprocess.SubprocessError):  # pragma: no cover
        return set()
    found: set[str] = set()
    for line in (result.stdout or "").splitlines():
        # e.g. " V....D libx264   libx264 H.264 / AVC ..." (type letter + 5 flags)
        match = re.match(r"^\s*[VAS][FSXBD.]{4,6}\s+(\S+)", line)
        if match:
            found.add(match.group(1))
    return found


def escape_filter_path(path: str | os.PathLike[str]) -> str:
    """Quote a path for use inside an FFmpeg filtergraph option value.

    Windows paths are normalised to forward slashes; ``:``, ``'``, ``\\`` and
    ``,`` are escaped, and the whole value is wrapped in single quotes.
    """
    value = str(path).replace("\\", "/")
    value = value.replace("'", "\\'").replace(":", "\\:").replace(",", "\\,")
    return f"'{value}'"


def probe_media(path: str | os.PathLike[str]) -> MediaInfo:
    """Read container/stream metadata with PyAV (bundled with faster-whisper)."""
    import av

    target = Path(path)
    if not target.is_file():
        raise InputError(f"Input file not found: {target}")
    try:
        container = av.open(str(target))
    except Exception as exc:
        raise InputError(f"Could not open media file: {exc}") from exc
    try:
        info = MediaInfo(path=str(target), size_bytes=target.stat().st_size, container=container.format.name)
        if container.duration:
            info.duration = container.duration / 1_000_000.0
        video = container.streams.video[0] if container.streams.video else None
        audio = container.streams.audio[0] if container.streams.audio else None
        if video is not None:
            info.has_video = True
            width = int(video.codec_context.width or 0)
            height = int(video.codec_context.height or 0)
            try:
                sar = Fraction(video.sample_aspect_ratio or 1)
            except (ZeroDivisionError, TypeError, ValueError):
                sar = Fraction(1)
            if sar != 1 and width:
                width = round(width * sar)
            rotate = 0
            try:
                rotate = int(video.metadata.get("rotate", 0) or 0) % 360
            except (TypeError, ValueError):
                rotate = 0
            if rotate in (90, 270):
                width, height = height, width
            info.width, info.height = width, height
            rate = video.average_rate or video.guessed_rate
            info.fps = float(rate) if rate else None
            info.video_codec = video.codec_context.name
            info.pix_fmt = video.codec_context.pix_fmt
            info.color_space = _colour_name(
                getattr(video.codec_context, "colorspace", None), _AV_COLOR_SPACES
            )
            info.color_range = _colour_name(
                getattr(video.codec_context, "color_range", None), _AV_COLOR_RANGES
            )
            if (info.pix_fmt or "").lower().startswith("yuvj"):
                info.color_range = "pc"
        if audio is not None:
            info.has_audio = True
            info.audio_codec = audio.codec_context.name
            info.sample_rate = int(audio.codec_context.sample_rate or 0) or None
            info.channels = int(audio.codec_context.channels or 0) or None
        if not info.has_video and not info.has_audio:
            raise InputError("The file does not contain a video or audio stream.")
        return info
    finally:
        container.close()


def _popen_kwargs() -> dict:
    if os.name == "nt":  # pragma: no cover - Windows only
        startup = subprocess.STARTUPINFO()
        startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startup.wShowWindow = 0
        return {"creationflags": CREATE_NO_WINDOW, "startupinfo": startup}
    return {}


def run_ffmpeg(
    binary: str,
    args: Sequence[str],
    *,
    duration: float | None = None,
    on_progress: Callable[[float], None] | None = None,
    cancel: threading.Event | None = None,
    cwd: str | os.PathLike[str] | None = None,
    error_cls: type[Exception] = RenderError,
    stdin_frames: Iterable[bytes] | None = None,
) -> str:
    """Run FFmpeg, reporting progress and honouring cancellation.

    *stdin_frames* is written to FFmpeg's standard input (``pipe:0``) by a
    background thread, which is how the emoji overlay stream is fed in.

    Returns the tail of stderr (useful for diagnostics) and raises
    *error_cls* when the process fails.
    """
    command = [binary, "-hide_banner", "-nostdin", "-y", "-progress", "pipe:1", "-nostats", *args]
    try:
        process = subprocess.Popen(
            command,
            stdin=subprocess.PIPE if stdin_frames is not None else subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=stdin_frames is None,
            encoding="utf-8" if stdin_frames is None else None,
            errors="replace" if stdin_frames is None else None,
            cwd=str(cwd) if cwd else None,
            **_popen_kwargs(),
        )
    except OSError as exc:
        raise FFmpegNotFoundError(f"Could not start FFmpeg: {exc}") from exc

    tail: list[str] = []
    writer_errors: list[BaseException] = []

    def drain_stderr() -> None:
        assert process.stderr is not None
        for line in process.stderr:
            if isinstance(line, bytes):
                line = line.decode("utf-8", "replace")
            tail.append(line.rstrip())
            del tail[:-60]

    def read_progress() -> None:
        assert process.stdout is not None
        for line in process.stdout:
            if isinstance(line, bytes):
                line = line.decode("utf-8", "replace")
            if on_progress is None or duration is None or duration <= 0:
                continue
            key, _, value = line.strip().partition("=")
            if key in ("out_time_us", "out_time_ms") and value.lstrip("-").isdigit():
                seconds = int(value) / 1_000_000.0
                on_progress(max(0.0, min(1.0, seconds / duration)))
            elif key == "progress" and value == "end":
                on_progress(1.0)

    def write_frames() -> None:
        assert process.stdin is not None
        try:
            for chunk in stdin_frames or ():
                process.stdin.write(chunk)
        except (BrokenPipeError, ConnectionResetError, ValueError, OSError):
            pass  # FFmpeg stopped early; its exit status reports why
        except BaseException as exc:  # pragma: no cover - defensive
            writer_errors.append(exc)
        finally:
            try:
                process.stdin.close()
            except Exception:
                pass

    threads = [
        threading.Thread(target=drain_stderr, daemon=True),
        threading.Thread(target=read_progress, daemon=True),
    ]
    if stdin_frames is not None:
        threads.append(threading.Thread(target=write_frames, daemon=True))
    for thread in threads:
        thread.start()

    try:
        while process.poll() is None:
            if cancel is not None and cancel.is_set():
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:  # pragma: no cover
                    process.kill()
                raise CancelledError("Render cancelled.")
            try:
                process.wait(timeout=0.1)
            except subprocess.TimeoutExpired:
                continue
    finally:
        for thread in threads:
            thread.join(timeout=2 if stdin_frames is None else 10)
        if process.poll() is None:  # pragma: no cover - defensive
            process.kill()

    if process.returncode != 0:
        message = "\n".join(tail[-12:]).strip() or f"FFmpeg exited with code {process.returncode}"
        raise error_cls(f"FFmpeg failed (exit code {process.returncode}): {message}")
    if writer_errors:
        raise error_cls(f"Could not write the overlay stream to FFmpeg: {writer_errors[0]}")
    return "\n".join(tail)
