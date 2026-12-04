"""JSON-lines event stream used to talk to the desktop app.

Every long-running command writes one JSON object per line to stdout:

    {"type": "progress", "stage": "transcribe", "progress": 0.42, "message": "..."}
    {"type": "result",   "ok": true, "data": {...}}
    {"type": "error",    "ok": false, "code": "...", "message": "..."}

Human-readable diagnostics go to stderr so they never corrupt the stream.
"""

from __future__ import annotations

import json
import sys
import time
from typing import Any, TextIO

from . import __version__
from .errors import EngineError


class Emitter:
    """Writes structured events (or plain text when ``json_mode`` is off)."""

    def __init__(
        self,
        *,
        json_mode: bool = True,
        stream: TextIO | None = None,
        err_stream: TextIO | None = None,
        quiet: bool = False,
    ) -> None:
        self.json_mode = json_mode
        self.stream = stream if stream is not None else sys.stdout
        self.err_stream = err_stream if err_stream is not None else sys.stderr
        self.quiet = quiet
        self._started = time.monotonic()

    # -- low level ---------------------------------------------------------
    def _write(self, payload: dict[str, Any]) -> None:
        if not self.json_mode:
            return
        try:
            self.stream.write(json.dumps(payload, ensure_ascii=False, default=_fallback) + "\n")
            self.stream.flush()
        except (BrokenPipeError, ValueError):  # pragma: no cover - caller went away
            pass

    # -- events ------------------------------------------------------------
    def progress(self, stage: str, progress: float, message: str | None = None, **extra: Any) -> None:
        """Report progress in the range 0..1 for a named pipeline stage."""
        progress = 0.0 if progress < 0 else 1.0 if progress > 1 else float(progress)
        payload: dict[str, Any] = {
            "type": "progress",
            "stage": stage,
            "progress": round(progress, 4),
            "elapsedMs": int((time.monotonic() - self._started) * 1000),
        }
        if message:
            payload["message"] = message
        payload.update(extra)
        self._write(payload)
        if not self.json_mode and not self.quiet:
            self._human_progress(stage, progress, message)

    def result(self, data: Any) -> None:
        payload = {"type": "result", "ok": True, "version": __version__, "data": data}
        if self.json_mode:
            self._write(payload)
        else:
            # Human mode: the result is still machine-readable, just indented.
            try:
                self.stream.write(json.dumps(payload, ensure_ascii=False, indent=2, default=_fallback) + "\n")
                self.stream.flush()
            except (BrokenPipeError, ValueError):  # pragma: no cover - caller went away
                pass

    def error(self, exc: BaseException) -> None:
        if isinstance(exc, EngineError):
            payload = exc.to_dict()
        else:
            payload = {"code": "UNEXPECTED_ERROR", "message": str(exc) or exc.__class__.__name__}
        payload.update({"type": "error", "ok": False})
        if self.json_mode:
            self._write(payload)
        else:
            try:
                self.err_stream.write(f"error: {payload['code']}: {payload['message']}\n")
                self.err_stream.flush()
            except (BrokenPipeError, ValueError):  # pragma: no cover
                pass

    def log(self, message: str) -> None:
        """Diagnostics - always stderr, never part of the JSON stream."""
        if not self.quiet:
            try:
                self.err_stream.write(message.rstrip("\n") + "\n")
                self.err_stream.flush()
            except (BrokenPipeError, ValueError):  # pragma: no cover
                pass

    def warn(self, message: str, code: str = "WARNING", **extra: Any) -> None:
        """A non-fatal problem the caller should know about."""
        payload: dict[str, Any] = {"type": "warning", "code": code, "message": message}
        payload.update(extra)
        self._write(payload)
        self.log(f"warning: {message}")

    # -- human mode --------------------------------------------------------
    def _human_progress(self, stage: str, progress: float, message: str | None) -> None:
        if sys.stderr.isatty():
            bar_width = 24
            filled = int(round(progress * bar_width))
            bar = "#" * filled + "-" * (bar_width - filled)
            text = f"\r[{bar}] {progress * 100:5.1f}%  {stage}"
            if message:
                text += f" - {message}"
            self.err_stream.write(text.ljust(96))
            self.err_stream.flush()
        else:
            self.err_stream.write(f"{stage}: {progress * 100:.0f}%{(' - ' + message) if message else ''}\n")


def _fallback(value: Any) -> Any:  # pragma: no cover - defensive
    if isinstance(value, (set, frozenset, tuple)):
        return list(value)
    if hasattr(value, "to_dict"):
        return value.to_dict()
    return str(value)
