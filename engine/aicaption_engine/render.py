"""Burning captions into video (and rendering stills) with FFmpeg."""

from __future__ import annotations

import os
import shutil
import tempfile
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from .emoji import SpriteRenderer, build_sprite_stream, compose_frame
from .errors import InputError, RenderError
from .events import Emitter
from .ffmpeg import MediaInfo, escape_filter_path, find_ffmpeg, probe_media, run_ffmpeg
from .layout import Layout

# Friendly name -> (encoder, arguments template)
CODECS: dict[str, tuple[str, list[str]]] = {
    "h264": ("libx264", ["-preset", "{preset}", "-crf", "{crf}", "-pix_fmt", "yuv420p"]),
    "h265": ("libx265", ["-preset", "{preset}", "-crf", "{crf}", "-pix_fmt", "yuv420p", "-tag:v", "hvc1"]),
    "vp9": ("libvpx-vp9", ["-crf", "{crf}", "-b:v", "0", "-row-mt", "1", "-pix_fmt", "yuv420p"]),
    "prores": ("prores", ["-profile:v", "3", "-pix_fmt", "yuv422p10le"]),
    "nvenc": ("h264_nvenc", ["-preset", "p5", "-rc", "vbr", "-cq", "{crf}", "-b:v", "0", "-pix_fmt", "yuv420p"]),
}

# Audio codecs that can be copied into MP4/MOV without surprises.
COPY_SAFE_AUDIO = frozenset({"aac", "mp3", "ac3", "eac3", "opus", "alac", "flac", "vorbis"})


@dataclass
class RenderOptions:
    codec: str = "h264"
    crf: int = 18
    preset: str = "medium"
    audio: str = "auto"  # auto | copy | aac | none
    audio_bitrate: str = "192k"
    faststart: bool = True
    scale: float = 1.0  # 0 < scale <= 1; below 1 the output is a small preview

    def encoder_args(self) -> list[str]:
        if self.codec not in CODECS:
            raise RenderError(
                f"Unknown codec '{self.codec}'",
                details={"available": sorted(CODECS)},
            )
        _, template = CODECS[self.codec]
        return [item.format(preset=self.preset, crf=self.crf) for item in template]

    def scale_filter(self) -> str:
        """``scale`` filter for a preview, or an empty string at full size.

        The captions are always laid out for the full frame and scaled with
        it, so a preview is exactly the final video at a lower resolution.
        Both sides are rounded down to an even number of pixels.
        """
        if not 0.0 < self.scale <= 1.0:
            raise RenderError("The render scale must be greater than 0 and at most 1.")
        if self.scale == 1.0:
            return ""
        return f"scale=trunc(iw*{self.scale}/2)*2:trunc(ih*{self.scale}/2)*2"

    def output_size(self, width: int | None, height: int | None) -> tuple[int | None, int | None]:
        """Frame size of the encoded file for a source of *width* x *height*."""
        if not width or not height:
            return width, height
        return 2 * int(width * self.scale / 2), 2 * int(height * self.scale / 2)


def _ass_filter(ass_path: Path, fonts_dir: Path) -> str:
    return f"ass=filename={escape_filter_path(ass_path)}:fontsdir={escape_filter_path(fonts_dir)}"


# PyAV colour-space names -> FFmpeg ``in_color_matrix`` / ``out_color_matrix`` values.
_MATRICES = {
    "itu709": "bt709",
    "bt709": "bt709",
    "itu601": "bt601",
    "bt601": "bt601",
    "smpte170m": "smpte170m",
    "bt470bg": "bt470bg",
    "smpte240m": "smpte240m",
    "fcc": "fcc",
    "bt2020": "bt2020nc",
    "bt2020nc": "bt2020nc",
    "bt2020c": "bt2020nc",
}


def colour_matrix(name: str | None, height: int | None) -> str:
    """FFmpeg colour-matrix name for a video colour space.

    Untagged video is assumed to be BT.709 from 720 lines up and BT.601 below,
    which is what every player does.  :func:`aicaption_engine.ass.ass_matrix`
    maps the same value to the header libass needs, so text and emoji always
    go through the same matrix as the frame they land on.
    """
    matrix = _MATRICES.get((name or "").lower())
    if matrix is None:
        matrix = "bt709" if (height or 0) >= 720 else "bt601"
    return matrix


def is_full_range(info: MediaInfo) -> bool:
    """True when the video stores YUV with the full 0-255 range (yuvj, JPEG)."""
    return (info.pix_fmt or "").lower().startswith("yuvj") or (info.color_range or "") == "pc"


def _overlay_conversion(info: MediaInfo) -> str:
    """Filter that turns the RGBA emoji band into the video's YUV + alpha.

    The emoji must go through the same matrix as the frame they land on,
    otherwise their colours shift slightly (most visibly on saturated yellows
    and reds).
    """
    matrix = colour_matrix(info.color_space, info.height)
    return (
        f"scale=out_color_matrix={matrix}:out_range={'pc' if is_full_range(info) else 'tv'},"
        "format=yuva420p"
    )


def _audio_args(options: RenderOptions, info: MediaInfo) -> list[str]:
    if options.audio == "none" or not info.has_audio:
        return ["-an"]
    copy = options.audio == "copy" or (
        options.audio == "auto" and (info.audio_codec or "") in COPY_SAFE_AUDIO
    )
    if copy:
        # ``?`` keeps the mapping optional so a missing audio stream is not an
        # error (probe says there is one, but a partial file may have lost it).
        return ["-map", "0:a?", "-c:a", "copy"]
    return ["-map", "0:a?", "-c:a", "aac", "-b:a", options.audio_bitrate]


def _container_args(output: Path, options: RenderOptions) -> list[str]:
    suffix = output.suffix.lower()
    if options.faststart and suffix in (".mp4", ".mov", ".m4v"):
        return ["-movflags", "+faststart"]
    return []


def _validate_encoder(binary: str, options: RenderOptions) -> None:
    from .ffmpeg import ffmpeg_encoders

    encoder = CODECS[options.codec][0]
    available = ffmpeg_encoders(binary)
    if available and encoder not in available:
        raise RenderError(
            f"This FFmpeg build cannot encode with '{encoder}'.",
            details={"available": sorted(available)},
        )


def render_video(
    input_path: str | os.PathLike[str],
    output_path: str | os.PathLike[str],
    ass_text: str,
    layout: Layout,
    *,
    fonts_dir: str | os.PathLike[str],
    emoji_font: str | os.PathLike[str] | None = None,
    options: RenderOptions | None = None,
    ffmpeg: str | None = None,
    emitter: Emitter | None = None,
    cancel: threading.Event | None = None,
    work_dir: str | os.PathLike[str] | None = None,
) -> dict[str, Any]:
    """Burn *ass_text* into the video and write *output_path*."""
    options = options or RenderOptions()
    binary = find_ffmpeg(ffmpeg)
    source = Path(input_path)
    target = Path(output_path)
    if not source.is_file():
        raise InputError(f"Input file not found: {source}")
    info = probe_media(source)
    if not info.has_video:
        raise InputError("The input file has no video stream to caption.")
    if info.width and info.height and (info.width != layout.width or info.height != layout.height):
        raise RenderError(
            "The caption layout was computed for a different frame size.",
            details={"layout": [layout.width, layout.height], "video": [info.width, info.height]},
        )
    _validate_encoder(binary, options)

    work = Path(work_dir) if work_dir else Path(tempfile.mkdtemp(prefix="aicaption-"))
    work.mkdir(parents=True, exist_ok=True)
    cleanup = work_dir is None
    try:
        ass_path = work / "captions.ass"
        ass_path.write_text(ass_text, encoding="utf-8")
        stream = None
        if emoji_font and layout.style.emoji:
            # No duration: the overlay stream is endless and FFmpeg stops
            # reading it when the video ends, so a wrong duration estimate
            # can never cut the output short.
            stream = build_sprite_stream(layout, emoji_font, fps=info.fps or 30.0)
            if stream and emitter:
                emitter.log(
                    f"emoji overlay: {stream.cues} cue(s), "
                    f"{stream.width}x{stream.height} band at {stream.x},{stream.y}"
                )

        scale = options.scale_filter()
        args: list[str] = ["-i", str(source)]
        if stream:
            args += [
                "-f",
                "rawvideo",
                "-pix_fmt",
                "rgba",
                "-s",
                f"{stream.width}x{stream.height}",
                "-framerate",
                f"{stream.fps:.6f}",
                "-i",
                "pipe:0",
            ]
            graph = (
                f"[0:v]{_ass_filter(ass_path, Path(fonts_dir))}[v];"
                f"[1:v]{_overlay_conversion(info)}[e];"
                f"[v][e]overlay=x={stream.x}:y={stream.y}:format=auto:"
                "eof_action=repeat:repeatlast=1:shortest=1"
                + (f",{scale}" if scale else "")
                + "[out]"
            )
            args += ["-filter_complex", graph, "-map", "[out]"]
        else:
            args += [
                "-vf",
                _ass_filter(ass_path, Path(fonts_dir)) + (f",{scale}" if scale else ""),
                "-map",
                "0:v:0",
            ]
        args += _audio_args(options, info)
        args += ["-c:v", CODECS[options.codec][0], *options.encoder_args()]
        args += _container_args(target, options)
        args += [str(target)]

        if emitter:
            emitter.progress("render", 0.0, "Encoding video")
        run_ffmpeg(
            binary,
            args,
            duration=info.duration,
            on_progress=(lambda value: emitter.progress("render", value)) if emitter else None,
            cancel=cancel,
            stdin_frames=stream.frames() if stream else None,
        )
        if emitter:
            emitter.progress("render", 1.0, "Done")
        width, height = options.output_size(info.width, info.height)
        return {
            "output": str(target),
            "duration": info.duration,
            "width": width,
            "height": height,
            "cues": len(layout.cues),
            "emojiSprites": stream.sprites if stream else 0,
            "codec": options.codec,
        }
    finally:
        if cleanup:
            shutil.rmtree(work, ignore_errors=True)


def _matte(black_path: Path, white_path: Path, target: Path) -> bool:
    """Turn renders on black and white into a straight-alpha RGBA image.

    libass composites onto the frame's RGB but leaves its alpha untouched, so
    a caption rendered on a transparent canvas would be invisible.  Rendering
    the same frame on black and on white gives, per pixel,
    ``black = colour * alpha`` and ``white = colour * alpha + (1 - alpha)``,
    from which both colour and alpha follow exactly.
    """
    try:
        import numpy as np
        from PIL import Image
    except Exception:  # pragma: no cover - optional dependency
        return False
    black = np.asarray(Image.open(black_path).convert("RGB")).astype(np.float32)
    white = np.asarray(Image.open(white_path).convert("RGB")).astype(np.float32)
    alpha = np.clip(255.0 - (white - black).mean(axis=2), 0.0, 255.0)
    safe = np.maximum(alpha, 1.0)[..., None]
    rgb = np.clip(black * 255.0 / safe, 0.0, 255.0)
    rgba = np.dstack([rgb, alpha]).astype(np.uint8)
    Image.fromarray(rgba, "RGBA").save(target)
    return True


def render_still(
    ass_text: str,
    layout: Layout,
    output_path: str | os.PathLike[str],
    *,
    time: float = 0.0,
    input_path: str | os.PathLike[str] | None = None,
    fonts_dir: str | os.PathLike[str],
    emoji_font: str | os.PathLike[str] | None = None,
    ffmpeg: str | None = None,
    transparent: bool = False,
    background: str = "#000000",
    matrix: str | None = None,
    full_range: bool = False,
) -> dict[str, Any]:
    """Render one captioned frame.

    With *input_path* the frame is taken from the video at *time*; with
    ``transparent`` the captions are rendered on a transparent canvas the size
    of the layout (handy for thumbnails and tests); otherwise the canvas is
    filled with *background*.  *matrix* and *full_range* describe the colour
    of the source video (see :func:`colour_matrix`); they must be the same
    values that were given to :func:`~aicaption_engine.ass.build_ass`.

    The canvas is YUV 4:4:4 rather than RGB on purpose: libass blends RGB
    frames through a limited-range round trip, which turns pure white into
    235 and black into 16.  On YUV frames it converts caption colours with the
    script's ``YCbCr Matrix``, so the PNG comes out with the exact style
    colours.
    """
    binary = find_ffmpeg(ffmpeg)
    target = Path(output_path)
    work = Path(tempfile.mkdtemp(prefix="aicaption-still-"))
    try:
        ass_path = work / "captions.ass"
        ass_path.write_text(ass_text, encoding="utf-8")
        filter_ass = _ass_filter(ass_path, Path(fonts_dir))
        from_video = bool(input_path) and not transparent

        # The canvas is created in the same matrix the captions are drawn with,
        # otherwise a background colour would come back slightly shifted.
        colour_name = colour_matrix(matrix, layout.height)

        def canvas(colour: str) -> list[str]:
            return [
                "-f",
                "lavfi",
                "-i",
                f"color=c={colour}:s={layout.width}x{layout.height}:r=25,"
                f"scale=out_color_matrix={colour_name}:out_range=tv,format=yuv444p",
            ]

        # Shift the canvas clock so libass renders the cue that is on screen at
        # *time* (a setpts inside the lavfi input is ignored).
        shift = f"setpts=PTS+{max(0.0, time):.3f}/TB,"
        to_rgb = (
            f"scale=in_color_matrix={colour_name}"
            f":in_range={'pc' if full_range else 'tv'}:out_range=pc,format=rgb24"
        )
        if from_video:
            source = ["-ss", f"{max(0.0, time):.3f}", "-copyts", "-i", str(input_path)]
        else:
            source = canvas(f"0x{background.lstrip('#')}")
        result: dict[str, Any] = {"output": str(target), "time": time, "transparent": False}
        if transparent:
            passes = []
            for name, colour in (("black", "black"), ("white", "white")):
                frame = work / f"{name}.png"
                run_ffmpeg(
                    binary,
                    [
                        *canvas(colour),
                        "-vf",
                        shift + filter_ass + "," + to_rgb,
                        "-frames:v",
                        "1",
                        "-update",
                        "1",
                        str(frame),
                    ],
                )
                passes.append(frame)
            matted = _matte(passes[0], passes[1], work / "matted.png")
            if not matted:
                shutil.copyfile(passes[0], target)
            else:
                frame_path = work / "matted.png"
                result["transparent"] = True
                if emoji_font and layout.style.emoji:
                    _composite_emoji(layout, emoji_font, time, frame_path)
                shutil.copyfile(frame_path, target)
            return result

        args = list(source)
        args += ["-vf", ("" if from_video else shift) + filter_ass + "," + to_rgb]
        args += ["-frames:v", "1", "-update", "1", str(target)]
        run_ffmpeg(binary, args)
        if emoji_font and layout.style.emoji:
            _composite_emoji(layout, emoji_font, time, target)
        return result
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _composite_emoji(layout: Layout, emoji_font: str | os.PathLike[str], time: float, frame_path: Path) -> None:
    """Draw the emoji of *time* onto an already rendered frame.

    Compositing happens here rather than in FFmpeg so the sprite keeps its
    exact sRGB colours, whatever the colour matrix of the video behind it.
    """
    from PIL import Image

    frame = compose_frame(layout, SpriteRenderer(emoji_font), time)
    if frame is None:
        return
    base = Image.open(frame_path).convert("RGBA")
    base.alpha_composite(frame)
    base.save(frame_path)


def render_still_sequence(
    ass_text: str,
    layout: Layout,
    output_dir: str | os.PathLike[str],
    *,
    times: list[float],
    fonts_dir: str | os.PathLike[str],
    emoji_font: str | os.PathLike[str] | None = None,
    ffmpeg: str | None = None,
    input_path: str | os.PathLike[str] | None = None,
    background: str = "#000000",
    matrix: str | None = None,
    full_range: bool = False,
    on_frame: Callable[[int, float], None] | None = None,
) -> list[str]:
    """Render several stills (used by tests and by the style gallery).

    The frames are written as ``frame_0000.png``, ``frame_0001.png``, ... in
    *output_dir*, one per entry of *times*, and their paths are returned.
    """
    directory = Path(output_dir)
    directory.mkdir(parents=True, exist_ok=True)
    outputs: list[str] = []
    for index, time in enumerate(times):
        target = directory / f"frame_{index:04d}.png"
        render_still(
            ass_text,
            layout,
            target,
            time=time,
            input_path=input_path,
            fonts_dir=fonts_dir,
            emoji_font=emoji_font,
            ffmpeg=ffmpeg,
            background=background,
            matrix=matrix,
            full_range=full_range,
        )
        outputs.append(str(target))
        if on_frame:
            on_frame(index, time)
    return outputs
