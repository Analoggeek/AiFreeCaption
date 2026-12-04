"""Command-line interface of the engine (JSON-lines protocol).

The desktop app and the website's local helper start this program and read one
JSON object per line from stdout:

    {"type": "progress", "stage": "render", "progress": 0.42, ...}
    {"type": "result",   "ok": true, "data": {...}}
    {"type": "error",    "ok": false, "code": "RENDER_FAILED", "message": "..."}

Exit codes: 0 success, 1 engine error, 2 unexpected error, 130 cancelled.
Human-readable diagnostics always go to stderr, so they can never corrupt the
stream.  With ``--human`` progress is printed as plain text instead.
"""

from __future__ import annotations

import argparse
import json
import platform
import signal
import sys
import threading
from pathlib import Path
from typing import Any, Callable

from . import PRODUCT_NAME, VENDOR, __version__
from .errors import CancelledError, EngineError, InputError
from .events import Emitter
from .paths import default_data_dir, find_fonts_dir, find_shared_dir, models_dir

Handler = Callable[[argparse.Namespace, Emitter, threading.Event], Any]


# ---------------------------------------------------------------------------
# Argument helpers
# ---------------------------------------------------------------------------


def _json_argument(inline: str | None, file: str | None, what: str) -> dict[str, Any] | None:
    if inline and file:
        raise InputError(f"Pass either --{what}-json or --{what}-file, not both.")
    if inline:
        try:
            data = json.loads(inline)
        except json.JSONDecodeError as exc:
            raise InputError(f"--{what}-json is not valid JSON: {exc}") from exc
    elif file:
        path = Path(file)
        if not path.is_file():
            raise InputError(f"{what.capitalize()} file not found: {path}")
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise InputError(f"{path} is not valid JSON: {exc}") from exc
    else:
        return None
    if not isinstance(data, dict):
        raise InputError(f"The {what} overrides must be a JSON object.")
    return data


def _add_style_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--style", default=None, help="preset id from shared/caption-styles.json")
    parser.add_argument("--style-json", default=None, help="style overrides as a JSON object")
    parser.add_argument("--style-file", default=None, help="file with style overrides (JSON)")
    parser.add_argument("--grouping-json", default=None, help="grouping overrides as a JSON object")
    parser.add_argument("--grouping-file", default=None, help="file with grouping overrides (JSON)")
    parser.add_argument("--emoji", dest="emoji", action="store_true", default=None, help="force auto-emoji on")
    parser.add_argument("--no-emoji", dest="emoji", action="store_false", help="force auto-emoji off")
    parser.add_argument("--hide-fillers", action="store_true", help="drop filler words (um, uh, ...)")


def _resolve_style(args: argparse.Namespace):
    from .styles import Grouping, Style, load_style_library

    library = load_style_library(args.shared_dir)
    style = library.resolve_style(args.style, _json_argument(args.style_json, args.style_file, "style"))
    grouping = library.resolve_grouping(args.style, _json_argument(args.grouping_json, args.grouping_file, "grouping"))
    if args.emoji is not None:
        style = style.merged({"emoji": args.emoji}).validated()
    return library, style, grouping


def _prepare(args: argparse.Namespace, emitter: Emitter):
    """Transcript -> cues, plus the resolved style and the transcript itself."""
    from .segments import build_cues, load_lexicon
    from .transcribe import load_transcript

    _, style, grouping = _resolve_style(args)
    transcript = load_transcript(args.transcript)
    emitter.progress("cues", 0.0, "Grouping words into captions")
    cues = build_cues(
        transcript,
        grouping,
        language=transcript.get("language"),
        emphasis=style.emphasis,
        emoji=style.emoji,
        hide_fillers=args.hide_fillers,
        lexicon=load_lexicon(args.shared_dir),
    )
    emitter.progress("cues", 1.0)
    return cues, style, grouping, transcript


def _fontbook(args: argparse.Namespace):
    from .fonts import load_fontbook

    return load_fontbook(args.fonts_dir)


def _emoji_font(args: argparse.Namespace, fontbook: Any) -> str | None:
    emoji = fontbook.emoji()
    return str(emoji.path) if emoji else None


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------


def cmd_info(args: argparse.Namespace, emitter: Emitter, cancel: threading.Event) -> dict[str, Any]:
    from .ffmpeg import ffmpeg_version, find_ffmpeg
    from .fonts import load_fontbook
    from .styles import load_style_library
    from .transcribe import installed_models

    fonts_dir = find_fonts_dir(args.fonts_dir, args.shared_dir)
    shared = find_shared_dir(args.shared_dir)
    data: dict[str, Any] = {
        "product": PRODUCT_NAME,
        "vendor": VENDOR,
        "version": __version__,
        "python": platform.python_version(),
        "platform": platform.platform(),
        "sharedDir": str(shared) if shared else None,
        "fontsDir": str(fonts_dir) if fonts_dir else None,
        "dataDir": str(default_data_dir() if not args.data_dir else Path(args.data_dir)),
        "modelsDir": str(models_dir(args.data_dir)),
        "models": installed_models(args.data_dir),
    }
    try:
        binary = find_ffmpeg(args.ffmpeg)
        data["ffmpeg"] = {"path": binary, "version": ffmpeg_version(binary)}
    except EngineError as exc:
        data["ffmpeg"] = {"path": None, "error": exc.message}
    if fonts_dir:
        book = load_fontbook(fonts_dir)
        data["fonts"] = len(book)
    if shared:
        data["styles"] = load_style_library(shared).ids()
    return data


def cmd_styles(args: argparse.Namespace, emitter: Emitter, cancel: threading.Event) -> dict[str, Any]:
    from .styles import load_style_library

    library = load_style_library(args.shared_dir)
    return {
        "defaults": {
            "style": library.default_style.to_dict(),
            "grouping": library.default_grouping.to_dict(),
        },
        "styles": [preset.to_dict() for preset in library.presets],
    }


def cmd_fonts(args: argparse.Namespace, emitter: Emitter, cancel: threading.Event) -> dict[str, Any]:
    book = _fontbook(args)
    return {"fonts": [font.to_dict() for font in book.all()]}


def cmd_models(args: argparse.Namespace, emitter: Emitter, cancel: threading.Event) -> dict[str, Any]:
    from .transcribe import list_models

    return {"models": list_models(args.data_dir), "dir": str(models_dir(args.data_dir))}


def cmd_download_model(args: argparse.Namespace, emitter: Emitter, cancel: threading.Event) -> dict[str, Any]:
    from .transcribe import download_model, model_size_bytes

    def report(value: float, message: str) -> None:
        emitter.progress("download", value, message, model=args.name)

    path = download_model(args.name, data_dir=args.data_dir, on_progress=report, cancel=cancel)
    return {"model": args.name, "path": str(path), "sizeBytes": model_size_bytes(args.name, args.data_dir)}


def cmd_delete_model(args: argparse.Namespace, emitter: Emitter, cancel: threading.Event) -> dict[str, Any]:
    from .transcribe import delete_model

    return {"model": args.name, "freedBytes": delete_model(args.name, args.data_dir)}


def cmd_probe(args: argparse.Namespace, emitter: Emitter, cancel: threading.Event) -> dict[str, Any]:
    from .ffmpeg import probe_media

    return probe_media(args.input).to_dict()


def cmd_transcribe(args: argparse.Namespace, emitter: Emitter, cancel: threading.Event) -> dict[str, Any]:
    from .exporters import write_text
    from .transcribe import TranscribeOptions, transcribe

    options = TranscribeOptions(
        model=args.model,
        language=args.language,
        task=args.task,
        device=args.device,
        compute_type=args.compute_type,
        cpu_threads=args.cpu_threads,
        beam_size=args.beam_size,
        vad_filter=not args.no_vad,
        word_timestamps=not args.no_word_timestamps,
        condition_on_previous_text=not args.no_condition,
        initial_prompt=args.prompt,
        hotwords=args.hotwords,
        download=args.download,
        data_dir=args.data_dir,
    )
    transcript = transcribe(args.input, options, emitter=emitter, cancel=cancel)
    if args.out:
        written = write_text(args.out, json.dumps(transcript, ensure_ascii=False, indent=2) + "\n")
        transcript["saved"] = {"path": str(Path(args.out)), "bytes": written}
    return transcript


def cmd_cues(args: argparse.Namespace, emitter: Emitter, cancel: threading.Event) -> dict[str, Any]:
    cues, style, grouping, transcript = _prepare(args, emitter)
    return {
        "cues": cues,
        "style": style.to_dict(),
        "grouping": grouping.to_dict(),
        "duration": transcript.get("duration"),
    }


def cmd_layout(args: argparse.Namespace, emitter: Emitter, cancel: threading.Event) -> dict[str, Any]:
    from .layout import layout_cues

    cues, style, grouping, transcript = _prepare(args, emitter)
    book = _fontbook(args)
    layout = layout_cues(
        cues,
        style,
        book,
        args.width,
        args.height,
        language=cues.get("language"),
        duration=transcript.get("duration"),
    )
    return {
        "cues": cues,
        "layout": layout.to_dict(),
        "style": style.to_dict(),
        "grouping": grouping.to_dict(),
    }


def cmd_export(args: argparse.Namespace, emitter: Emitter, cancel: threading.Event) -> dict[str, Any]:
    from .ass import build_ass
    from .exporters import ExportOptions, export, write_text
    from .layout import layout_cues

    fmt = args.format.lower().lstrip(".")
    cues, style, grouping, transcript = _prepare(args, emitter)
    if fmt == "ass":
        book = _fontbook(args)
        layout = layout_cues(
            cues,
            style,
            book,
            args.width,
            args.height,
            language=cues.get("language"),
            duration=transcript.get("duration"),
        )
        text = build_ass(layout, args.title)
    else:
        text = export(cues, fmt, ExportOptions(uppercase=args.uppercase, emoji=not args.strip_emoji))
    written = write_text(args.out, text)
    return {"output": str(Path(args.out)), "bytes": written, "format": fmt, "cues": len(cues.get("cues", []))}


def cmd_render(args: argparse.Namespace, emitter: Emitter, cancel: threading.Event) -> dict[str, Any]:
    from .ass import build_ass
    from .ffmpeg import probe_media
    from .layout import layout_cues
    from .render import RenderOptions, is_full_range, render_video

    cues, style, grouping, transcript = _prepare(args, emitter)
    info = probe_media(args.input)
    if not info.width or not info.height:
        raise InputError("Could not determine the frame size of the input video.")
    book = _fontbook(args)
    layout = layout_cues(
        cues,
        style,
        book,
        info.width,
        info.height,
        language=cues.get("language"),
        duration=info.duration or transcript.get("duration"),
    )
    # libass has to convert caption colours with the video's own matrix.
    ass = build_ass(layout, args.title, matrix=info.color_space, full_range=is_full_range(info))
    options = RenderOptions(
        codec=args.codec,
        crf=args.crf,
        preset=args.preset,
        audio=args.audio,
        audio_bitrate=args.audio_bitrate,
        faststart=not args.no_faststart,
        scale=args.scale,
    )
    return render_video(
        args.input,
        args.out,
        ass,
        layout,
        fonts_dir=book.fonts_dir,
        emoji_font=_emoji_font(args, book),
        options=options,
        ffmpeg=args.ffmpeg,
        emitter=emitter,
        cancel=cancel,
        work_dir=args.work_dir,
    )


def cmd_still(args: argparse.Namespace, emitter: Emitter, cancel: threading.Event) -> dict[str, Any]:
    from .ass import build_ass
    from .ffmpeg import probe_media
    from .layout import layout_cues
    from .render import is_full_range, render_still

    cues, style, grouping, transcript = _prepare(args, emitter)
    matrix = None
    full_range = False
    if args.input:
        info = probe_media(args.input)
        width, height = info.width or args.width, info.height or args.height
        matrix, full_range = info.color_space, is_full_range(info)
    else:
        width, height = args.width, args.height
    book = _fontbook(args)
    layout = layout_cues(
        cues,
        style,
        book,
        width,
        height,
        language=cues.get("language"),
        duration=transcript.get("duration"),
    )
    ass = build_ass(layout, args.title, matrix=matrix, full_range=full_range)
    return render_still(
        ass,
        layout,
        args.out,
        time=args.time,
        input_path=args.input,
        fonts_dir=book.fonts_dir,
        emoji_font=_emoji_font(args, book),
        ffmpeg=args.ffmpeg,
        transparent=args.transparent,
        background=args.background,
        matrix=matrix,
        full_range=full_range,
    )


# ---------------------------------------------------------------------------
# Parser
# ---------------------------------------------------------------------------


def _add_global_options(parser: argparse.ArgumentParser, suppress: bool = False) -> None:
    """Options accepted both before and after the sub-command."""
    default = argparse.SUPPRESS if suppress else None
    flag_default = argparse.SUPPRESS if suppress else False
    parser.add_argument("--human", action="store_true", default=flag_default,
                        help="plain-text progress instead of JSON lines")
    parser.add_argument("--quiet", action="store_true", default=flag_default,
                        help="no diagnostics on stderr")
    parser.add_argument("--shared-dir", default=default, help="directory with caption-styles.json and fonts/")
    parser.add_argument("--fonts-dir", default=default, help="directory with the bundled font pack")
    parser.add_argument("--data-dir", default=default, help="per-user data directory (models, cache)")
    parser.add_argument("--ffmpeg", default=default, help="path to an FFmpeg binary with libass")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="aicaption-engine",
        description=f"{PRODUCT_NAME} engine - offline transcription and caption rendering.",
    )
    parser.add_argument("--version", action="version", version=f"aicaption-engine {__version__}")
    _add_global_options(parser)
    common = argparse.ArgumentParser(add_help=False)
    _add_global_options(common, suppress=True)
    sub = parser.add_subparsers(dest="command", required=True, parser_class=argparse.ArgumentParser)

    sub.add_parser("info", parents=[common], help="engine, FFmpeg, font and model status").set_defaults(
        handler=cmd_info
    )
    sub.add_parser("styles", parents=[common], help="caption presets and defaults").set_defaults(handler=cmd_styles)
    sub.add_parser("fonts", parents=[common], help="bundled fonts").set_defaults(handler=cmd_fonts)

    models = sub.add_parser("models", parents=[common], help="speech models and what is installed")
    models.set_defaults(handler=cmd_models)

    download = sub.add_parser("download-model", parents=[common], help="download a speech model")
    download.add_argument("name")
    download.set_defaults(handler=cmd_download_model)

    delete = sub.add_parser("delete-model", parents=[common], help="delete an installed speech model")
    delete.add_argument("name")
    delete.set_defaults(handler=cmd_delete_model)

    probe = sub.add_parser("probe", parents=[common], help="read video/audio metadata")
    probe.add_argument("input")
    probe.set_defaults(handler=cmd_probe)

    transcribe = sub.add_parser("transcribe", parents=[common], help="speech-to-text with word timestamps")
    transcribe.add_argument("input")
    transcribe.add_argument("--model", default="base", help="model name or path to a model directory")
    transcribe.add_argument("--language", default=None, help="language code (default: detect)")
    transcribe.add_argument("--task", default="transcribe", choices=["transcribe", "translate"])
    transcribe.add_argument("--device", default="auto", choices=["auto", "cpu", "cuda"])
    transcribe.add_argument("--compute-type", default="default")
    transcribe.add_argument("--cpu-threads", type=int, default=0)
    transcribe.add_argument("--beam-size", type=int, default=5)
    transcribe.add_argument("--no-vad", action="store_true", help="do not skip silent passages")
    transcribe.add_argument("--no-word-timestamps", action="store_true")
    transcribe.add_argument("--no-condition", action="store_true", help="do not condition on previous text")
    transcribe.add_argument("--prompt", default=None, help="initial prompt (names, jargon)")
    transcribe.add_argument("--hotwords", default=None)
    transcribe.add_argument("--download", action="store_true", help="download the model if it is missing")
    transcribe.add_argument("--out", default=None, help="also write the transcript JSON to this file")
    transcribe.set_defaults(handler=cmd_transcribe)

    cues = sub.add_parser("cues", parents=[common], help="group a transcript into caption cues")
    cues.add_argument("--transcript", required=True)
    _add_style_options(cues)
    cues.set_defaults(handler=cmd_cues)

    layout = sub.add_parser("layout", parents=[common], help="per-word caption layout for a frame size")
    layout.add_argument("--transcript", required=True)
    layout.add_argument("--width", type=int, default=1920)
    layout.add_argument("--height", type=int, default=1080)
    _add_style_options(layout)
    layout.set_defaults(handler=cmd_layout)

    export = sub.add_parser("export", parents=[common], help="write SRT / VTT / TXT / JSON / ASS")
    export.add_argument("--transcript", required=True)
    export.add_argument("--format", default="srt", choices=["srt", "vtt", "txt", "json", "ass"])
    export.add_argument("--out", required=True)
    export.add_argument("--uppercase", action="store_true")
    export.add_argument("--strip-emoji", action="store_true", help="leave emoji out of the subtitle text")
    export.add_argument("--width", type=int, default=1920)
    export.add_argument("--height", type=int, default=1080)
    export.add_argument("--title", default=PRODUCT_NAME)
    _add_style_options(export)
    export.set_defaults(handler=cmd_export)

    render = sub.add_parser("render", parents=[common], help="burn captions into a video")
    render.add_argument("--input", required=True)
    render.add_argument("--transcript", required=True)
    render.add_argument("--out", required=True)
    render.add_argument("--codec", default="h264", choices=["h264", "h265", "vp9", "prores", "nvenc"])
    render.add_argument("--crf", type=int, default=18)
    render.add_argument("--preset", default="medium")
    render.add_argument("--audio", default="auto", choices=["auto", "copy", "aac", "none"])
    render.add_argument("--audio-bitrate", default="192k")
    render.add_argument("--no-faststart", action="store_true")
    render.add_argument("--scale", type=float, default=1.0, help="output size as a fraction of the input (previews)")
    render.add_argument("--work-dir", default=None, help="keep intermediate files here")
    render.add_argument("--title", default=PRODUCT_NAME)
    _add_style_options(render)
    render.set_defaults(handler=cmd_render)

    still = sub.add_parser("still", parents=[common], help="render one captioned frame")
    still.add_argument("--transcript", required=True)
    still.add_argument("--out", required=True)
    still.add_argument("--time", type=float, default=0.0)
    still.add_argument("--input", default=None, help="take the frame from this video")
    still.add_argument("--width", type=int, default=1920)
    still.add_argument("--height", type=int, default=1080)
    still.add_argument("--transparent", action="store_true")
    still.add_argument("--background", default="#000000")
    still.add_argument("--title", default=PRODUCT_NAME)
    _add_style_options(still)
    still.set_defaults(handler=cmd_still)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    emitter = Emitter(json_mode=not args.human, quiet=args.quiet)
    cancel = threading.Event()

    def on_signal(signum: int, frame: Any) -> None:  # pragma: no cover - signal path
        cancel.set()
        emitter.log("cancelling ...")

    for name in ("SIGINT", "SIGTERM"):
        signal_number = getattr(signal, name, None)
        if signal_number is not None:
            try:
                signal.signal(signal_number, on_signal)
            except (ValueError, OSError):  # pragma: no cover - non-main thread
                pass

    try:
        data = args.handler(args, emitter, cancel)
        emitter.result(data)
        return 0
    except CancelledError as exc:
        emitter.error(exc)
        return 130
    except EngineError as exc:
        emitter.error(exc)
        return 1
    except Exception as exc:  # noqa: BLE001 - the CLI must never print a traceback to stdout
        if not args.quiet:
            import traceback

            traceback.print_exc(file=sys.stderr)
        emitter.error(exc)
        return 2


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
