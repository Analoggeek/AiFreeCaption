"""Subtitle and transcript exporters: SRT, WebVTT, plain text, JSON, ASS.

Every exporter works from the same cue document the renderer uses, so the
exported subtitles always match the burned-in captions word for word.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .errors import InputError
from .fonts import script_for_language, script_uses_spaces
from .segments import cues_to_text

EXPORT_FORMATS = ("srt", "vtt", "txt", "json", "ass")
MIN_SUBTITLE_DURATION = 0.05


@dataclass
class ExportOptions:
    uppercase: bool = False
    emoji: bool = True  # append the emoji of a word to the subtitle text


def _timestamp(seconds: float, separator: str) -> str:
    total = max(0, int(round(seconds * 1000)))
    hours, rest = divmod(total, 3_600_000)
    minutes, rest = divmod(rest, 60_000)
    secs, millis = divmod(rest, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}{separator}{millis:03d}"


def _windows(cues: list[dict[str, Any]]) -> list[tuple[float, float]]:
    """(start, end) of every cue, guaranteed non-overlapping and non-empty."""
    windows: list[tuple[float, float]] = []
    for index, cue in enumerate(cues):
        start = float(cue.get("start", 0.0))
        if windows and start < windows[-1][1]:
            start = windows[-1][1]  # a cue closer than the minimum follows its predecessor
        end = max(float(cue.get("end", start)), start + MIN_SUBTITLE_DURATION)
        if index + 1 < len(cues):
            end = min(end, max(start + MIN_SUBTITLE_DURATION, float(cues[index + 1].get("start", end))))
        windows.append((start, end))
    return windows


def cue_text(cue: dict[str, Any], *, spaced: bool = True, options: ExportOptions | None = None) -> str:
    """Text of one cue, one line per wrapped line."""
    options = options or ExportOptions()
    joiner = " " if spaced else ""
    lines: list[str] = []
    for line in cue.get("lines", []):
        parts: list[str] = []
        for word in line:
            text = str(word.get("text", "")).strip()
            if not text:
                continue
            if options.uppercase:
                text = text.upper()
            emoji = word.get("emoji")
            if options.emoji and emoji:
                text = f"{text} {emoji}" if spaced else f"{text}{emoji}"
            parts.append(text)
        if parts:
            lines.append(joiner.join(parts))
    return "\n".join(lines)


def to_srt(cues: dict[str, Any], options: ExportOptions | None = None) -> str:
    options = options or ExportOptions()
    spaced = script_uses_spaces(script_for_language(cues.get("language")))
    blocks: list[str] = []
    for number, (cue, (start, end)) in enumerate(zip(cues.get("cues", []), _windows(cues.get("cues", []))), 1):
        text = cue_text(cue, spaced=spaced, options=options)
        if not text:
            continue
        blocks.append(f"{number}\n{_timestamp(start, ',')} --> {_timestamp(end, ',')}\n{text}")
    return "\n\n".join(blocks) + ("\n" if blocks else "")


def to_vtt(cues: dict[str, Any], options: ExportOptions | None = None) -> str:
    options = options or ExportOptions()
    spaced = script_uses_spaces(script_for_language(cues.get("language")))
    blocks: list[str] = []
    for cue, (start, end) in zip(cues.get("cues", []), _windows(cues.get("cues", []))):
        text = cue_text(cue, spaced=spaced, options=options)
        if not text:
            continue
        blocks.append(f"{_timestamp(start, '.')} --> {_timestamp(end, '.')}\n{text}")
    return "WEBVTT\n\n" + "\n\n".join(blocks) + ("\n" if blocks else "")


def to_txt(cues: dict[str, Any], options: ExportOptions | None = None) -> str:
    options = options or ExportOptions()
    spaced = script_uses_spaces(script_for_language(cues.get("language")))
    lines: list[str] = []
    for cue in cues.get("cues", []):
        text = cue_text(cue, spaced=spaced, options=options).replace("\n", " " if spaced else "")
        if text:
            lines.append(text)
    return "\n".join(lines) + ("\n" if lines else "")


def to_transcript_text(transcript: dict[str, Any]) -> str:
    """Plain text of a transcript document (one line per segment)."""
    parts: list[str] = []
    for segment in transcript.get("segments", []):
        text = str(segment.get("text", "")).strip()
        if text:
            parts.append(text)
    if parts:
        return "\n".join(parts) + "\n"
    return cues_to_text({"cues": []})


def to_json(cues: dict[str, Any]) -> str:
    return json.dumps(cues, ensure_ascii=False, indent=2) + "\n"


def export(cues: dict[str, Any], fmt: str, options: ExportOptions | None = None) -> str:
    """Serialise a cue document in *fmt* (everything except ASS)."""
    fmt = fmt.lower().lstrip(".")
    if fmt == "srt":
        return to_srt(cues, options)
    if fmt in ("vtt", "webvtt"):
        return to_vtt(cues, options)
    if fmt in ("txt", "text"):
        return to_txt(cues, options)
    if fmt == "json":
        return to_json(cues)
    raise InputError(
        f"Unknown export format '{fmt}'.",
        details={"available": [item for item in EXPORT_FORMATS if item != "ass"]},
    )


def write_text(path: str | os.PathLike[str], text: str) -> int:
    """Write *text* as UTF-8; returns the number of bytes written."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    data = text.encode("utf-8")
    target.write_bytes(data)
    return len(data)
