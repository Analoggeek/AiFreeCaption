"""Typed errors with stable machine-readable codes.

The desktop app and the CLI both rely on ``code`` to decide what to show the
user (for example "the model is not installed" versus "FFmpeg crashed").
"""

from __future__ import annotations

from typing import Any


class EngineError(Exception):
    """Base class for every error the engine reports to its caller."""

    code = "ENGINE_ERROR"

    def __init__(self, message: str, *, code: str | None = None, details: Any = None) -> None:
        super().__init__(message)
        self.message = message
        if code:
            self.code = code
        self.details = details

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {"code": self.code, "message": self.message}
        if self.details is not None:
            payload["details"] = self.details
        return payload


class InputError(EngineError):
    """The input file is missing, unreadable or not a supported video."""

    code = "INPUT_ERROR"


class StyleError(EngineError):
    """A caption style or grouping configuration is invalid."""

    code = "STYLE_ERROR"


class FontError(EngineError):
    """The bundled font pack is missing or a font cannot be used."""

    code = "FONT_ERROR"


class ModelNotFoundError(EngineError):
    """The requested Whisper model is not installed locally."""

    code = "MODEL_NOT_FOUND"


class ModelDownloadError(EngineError):
    """Downloading a Whisper model failed."""

    code = "MODEL_DOWNLOAD_FAILED"


class FFmpegNotFoundError(EngineError):
    """No usable FFmpeg binary was found."""

    code = "FFMPEG_NOT_FOUND"


class RenderError(EngineError):
    """FFmpeg failed while rendering captions."""

    code = "RENDER_FAILED"


class TranscriptionError(EngineError):
    """Transcription failed."""

    code = "TRANSCRIPTION_FAILED"


class CancelledError(EngineError):
    """The operation was cancelled by the user."""

    code = "CANCELLED"
