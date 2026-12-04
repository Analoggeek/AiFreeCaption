"""Speech-to-text with word-level timestamps.

Wraps faster-whisper (CTranslate2 Whisper) and turns its output into the
engine's transcript document - the single source of truth every later stage
(grouping, layout, export, burn-in) reads from.

Models are stored one directory per model under the per-user data directory
(``<data>/models/<name>/``), so the app can show what is installed, download
models on demand and never needs a network connection while transcribing.
"""

from __future__ import annotations

import os
import shutil
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from . import __version__
from .errors import (
    CancelledError,
    InputError,
    ModelDownloadError,
    ModelNotFoundError,
    TranscriptionError,
)
from .events import Emitter
from .paths import ensure_dir, models_dir

# Files a CTranslate2 Whisper model needs.
MODEL_FILES = ("config.json", "model.bin", "tokenizer.json", "preprocessor_config.json")

# name -> (Hugging Face repository, approximate download size in MB, English-only)
MODEL_CATALOG: dict[str, tuple[str, int, bool]] = {
    "tiny": ("Systran/faster-whisper-tiny", 75, False),
    "tiny.en": ("Systran/faster-whisper-tiny.en", 75, True),
    "base": ("Systran/faster-whisper-base", 145, False),
    "base.en": ("Systran/faster-whisper-base.en", 145, True),
    "small": ("Systran/faster-whisper-small", 484, False),
    "small.en": ("Systran/faster-whisper-small.en", 484, True),
    "medium": ("Systran/faster-whisper-medium", 1530, False),
    "medium.en": ("Systran/faster-whisper-medium.en", 1530, True),
    "large-v3-turbo": ("mobiuslabsgmbh/faster-whisper-large-v3-turbo", 1620, False),
    "large-v3": ("Systran/faster-whisper-large-v3", 3090, False),
    "large-v2": ("Systran/faster-whisper-large-v2", 3090, False),
    "large-v1": ("Systran/faster-whisper-large-v1", 3090, False),
    "distil-small.en": ("Systran/faster-distil-whisper-small.en", 830, True),
    "distil-medium.en": ("Systran/faster-distil-whisper-medium.en", 1530, True),
    "distil-large-v2": ("Systran/faster-distil-whisper-large-v2", 1530, False),
    "distil-large-v3": ("Systran/faster-distil-whisper-large-v3", 1530, False),
}

# Models shown first in the UI, best quality per size first.
RECOMMENDED = ("base", "small", "medium", "large-v3-turbo", "tiny")

ProgressCallback = Callable[[float, str], None]


@dataclass
class TranscribeOptions:
    model: str = "base"
    language: str | None = None  # None = detect
    task: str = "transcribe"  # or "translate" (to English)
    device: str = "auto"  # auto | cpu | cuda
    compute_type: str = "default"  # default | int8 | int8_float16 | float16 | float32
    cpu_threads: int = 0
    beam_size: int = 5
    vad_filter: bool = True
    word_timestamps: bool = True
    condition_on_previous_text: bool = True
    initial_prompt: str | None = None
    hotwords: str | None = None
    download: bool = False  # fetch the model if it is not installed
    data_dir: str | None = None


# ---------------------------------------------------------------------------
# Model management
# ---------------------------------------------------------------------------


def model_dir(name: str, data_dir: str | os.PathLike[str] | None = None) -> Path:
    return models_dir(data_dir) / name


def is_installed(name: str, data_dir: str | os.PathLike[str] | None = None) -> bool:
    """True when *name* is a model directory with the files Whisper needs."""
    directory = model_dir(name, data_dir)
    return all((directory / file).is_file() for file in ("config.json", "model.bin", "tokenizer.json"))


def installed_models(data_dir: str | os.PathLike[str] | None = None) -> list[str]:
    root = models_dir(data_dir)
    if not root.is_dir():
        return []
    return sorted(item.name for item in root.iterdir() if item.is_dir() and is_installed(item.name, data_dir))


def model_size_bytes(name: str, data_dir: str | os.PathLike[str] | None = None) -> int:
    directory = model_dir(name, data_dir)
    if not directory.is_dir():
        return 0
    return sum(item.stat().st_size for item in directory.rglob("*") if item.is_file())


def list_models(data_dir: str | os.PathLike[str] | None = None) -> list[dict[str, Any]]:
    """The catalogue, annotated with what is installed locally."""
    installed = set(installed_models(data_dir))
    entries: list[dict[str, Any]] = []
    for name, (repo, megabytes, english_only) in MODEL_CATALOG.items():
        entries.append(
            {
                "id": name,
                "repo": repo,
                "downloadMb": megabytes,
                "englishOnly": english_only,
                "installed": name in installed,
                "sizeBytes": model_size_bytes(name, data_dir) if name in installed else 0,
                "recommended": name in RECOMMENDED,
            }
        )
    for name in sorted(installed - set(MODEL_CATALOG)):
        entries.append(
            {
                "id": name,
                "repo": None,
                "downloadMb": 0,
                "englishOnly": False,
                "installed": True,
                "sizeBytes": model_size_bytes(name, data_dir),
                "recommended": False,
            }
        )
    return entries


def download_model(
    name: str,
    *,
    data_dir: str | os.PathLike[str] | None = None,
    on_progress: ProgressCallback | None = None,
    cancel: threading.Event | None = None,
) -> Path:
    """Download *name* from the Hugging Face Hub into the models directory.

    huggingface_hub is called directly (instead of faster-whisper's helper)
    so the files land in a predictable per-model directory and progress can be
    reported.
    """
    try:
        name, repo = _resolve_model(name)
    except ModelNotFoundError:
        raise
    try:
        import huggingface_hub
    except ImportError as exc:  # pragma: no cover - dependency missing
        raise ModelDownloadError("huggingface_hub is not installed.") from exc

    target = ensure_dir(model_dir(name, data_dir))
    if is_installed(name, data_dir):
        if on_progress:
            on_progress(1.0, "Already installed")
        return target

    # The catalogue size keeps the denominator stable while the per-file bars
    # of the hub appear one after another.
    expected = MODEL_CATALOG[name][1] * 1_000_000 if name in MODEL_CATALOG else 0
    tracker = _ProgressTracker(on_progress, expected_bytes=expected)
    if cancel is not None and cancel.is_set():
        raise CancelledError("Model download cancelled.")
    try:
        huggingface_hub.snapshot_download(
            repo,
            local_dir=str(target),
            allow_patterns=["config.json", "preprocessor_config.json", "model.bin", "tokenizer.json", "vocabulary.*"],
            tqdm_class=tracker.tqdm_class(),
        )
    except Exception as exc:
        if cancel is not None and cancel.is_set():
            raise CancelledError("Model download cancelled.") from exc
        raise ModelDownloadError(
            f"Could not download the '{name}' model: {exc}",
            details={"model": name, "repo": repo, "directory": str(target)},
        ) from exc
    if not is_installed(name, data_dir):
        raise ModelDownloadError(
            f"The download of '{name}' finished but the model files are missing.",
            details={"model": name, "directory": str(target)},
        )
    if on_progress:
        on_progress(1.0, "Installed")
    return target


def delete_model(name: str, data_dir: str | os.PathLike[str] | None = None) -> int:
    """Remove an installed model; returns the number of bytes freed."""
    directory = model_dir(name, data_dir)
    if not directory.is_dir():
        raise ModelNotFoundError(
            f"The model '{name}' is not installed.",
            details={"model": name, "installed": installed_models(data_dir)},
        )
    freed = model_size_bytes(name, data_dir)
    shutil.rmtree(directory, ignore_errors=True)
    return freed


class _ProgressTracker:
    """Turns huggingface_hub's per-file tqdm bars into one 0..1 progress value."""

    def __init__(self, on_progress: ProgressCallback | None, expected_bytes: int = 0) -> None:
        self.on_progress = on_progress
        self.expected = float(expected_bytes)
        self.totals: dict[str, float] = {}
        self.done: dict[str, float] = {}
        self._last_emit = 0.0
        self._last_value = -1.0

    def tqdm_class(self) -> type:
        tracker = self
        try:
            from huggingface_hub.utils import tqdm as base
        except Exception:  # pragma: no cover - very old/new hub versions
            from tqdm.auto import tqdm as base  # type: ignore[no-redef]

        class TrackedTqdm(base):  # type: ignore[misc, valid-type]
            def __init__(self, *args: Any, **kwargs: Any) -> None:
                kwargs.setdefault("disable", True)
                super().__init__(*args, **kwargs)
                self._key = str(getattr(self, "desc", "") or id(self))
                self._seen = 0.0
                if self.total:
                    tracker.totals[self._key] = float(self.total)
                    tracker.done.setdefault(self._key, 0.0)

            def update(self, n: float = 1) -> Any:
                result = super().update(n)
                # A disabled tqdm bar does not count, so the bytes are counted here.
                self._seen += float(n)
                tracker.done[self._key] = self._seen
                tracker._emit()
                return result

        return TrackedTqdm

    def _emit(self) -> None:
        if self.on_progress is None:
            return
        total = max(sum(self.totals.values()), self.expected)
        if total <= 0:
            return
        value = min(1.0, sum(self.done.values()) / total)
        if value <= self._last_value:
            return  # a progress bar never runs backwards
        now = time.monotonic()
        if value - self._last_value < 0.01 and now - self._last_emit < 0.5:
            return
        self._last_value = value
        self._last_emit = now
        self.on_progress(value, "Downloading model")


def _resolve_model(name: str) -> tuple[str, str]:
    """(directory name, repository) of a catalogue model."""
    if name in MODEL_CATALOG:
        return name, MODEL_CATALOG[name][0]
    if "/" in name:
        return name.replace("/", "--"), name
    raise ModelNotFoundError(
        f"Unknown model '{name}'.",
        details={"available": list(MODEL_CATALOG)},
    )


# ---------------------------------------------------------------------------
# Transcription
# ---------------------------------------------------------------------------


def transcribe(
    media_path: str | os.PathLike[str],
    options: TranscribeOptions | None = None,
    *,
    emitter: Emitter | None = None,
    cancel: threading.Event | None = None,
) -> dict[str, Any]:
    """Transcribe a video or audio file into the engine's transcript document."""
    options = options or TranscribeOptions()
    source = Path(media_path)
    if not source.is_file():
        raise InputError(f"Input file not found: {source}")

    path = _model_path(options, emitter, cancel)
    try:
        from faster_whisper import WhisperModel
    except ImportError as exc:  # pragma: no cover - dependency missing
        raise TranscriptionError(
            "faster-whisper is not installed. Install the engine's dependencies."
        ) from exc

    if emitter:
        emitter.progress("transcribe", 0.0, f"Loading the {options.model} model")
    if cancel is not None and cancel.is_set():
        raise CancelledError("Transcription cancelled.")
    try:
        model = WhisperModel(
            str(path),
            device=options.device,
            compute_type=options.compute_type,
            cpu_threads=options.cpu_threads,
            local_files_only=True,
        )
    except Exception as exc:
        raise TranscriptionError(
            f"Could not load the '{options.model}' model: {exc}",
            details={"model": options.model, "path": str(path)},
        ) from exc

    try:
        segments, info = model.transcribe(
            str(source),
            language=options.language or None,
            task=options.task,
            beam_size=options.beam_size,
            word_timestamps=options.word_timestamps,
            vad_filter=options.vad_filter,
            condition_on_previous_text=options.condition_on_previous_text,
            initial_prompt=options.initial_prompt,
            hotwords=options.hotwords,
        )
    except Exception as exc:
        raise TranscriptionError(
            f"Transcription failed: {exc}",
            details={"input": str(source), "model": options.model},
        ) from exc

    duration = float(getattr(info, "duration", 0.0) or 0.0)
    documents: list[dict[str, Any]] = []
    texts: list[str] = []
    for segment in segments:
        if cancel is not None and cancel.is_set():
            raise CancelledError("Transcription cancelled.")
        text = str(segment.text).strip()
        texts.append(text)
        words: list[dict[str, Any]] = []
        for word in segment.words or []:
            value = str(word.word).strip()
            if not value:
                continue
            words.append(
                {
                    "text": value,
                    "start": round(float(word.start), 3),
                    "end": round(float(word.end), 3),
                    "probability": round(float(word.probability), 4),
                }
            )
        documents.append(
            {
                "id": int(segment.id),
                "start": round(float(segment.start), 3),
                "end": round(float(segment.end), 3),
                "text": text,
                "words": words,
            }
        )
        if emitter and duration > 0:
            emitter.progress("transcribe", min(0.99, float(segment.end) / duration))

    transcript = {
        "version": 1,
        "engine": __version__,
        "model": options.model,
        "language": str(getattr(info, "language", "") or options.language or "en"),
        "languageProbability": round(float(getattr(info, "language_probability", 0.0) or 0.0), 4),
        "duration": round(duration, 3),
        "text": " ".join(part for part in texts if part),
        "segments": documents,
    }
    if emitter:
        emitter.progress("transcribe", 1.0, "Done")
    return transcript


def _model_path(
    options: TranscribeOptions,
    emitter: Emitter | None,
    cancel: threading.Event | None,
) -> Path:
    """Local directory of the model, downloading it first when allowed."""
    custom = Path(options.model)
    if custom.is_dir() and (custom / "model.bin").is_file():
        return custom
    name, _ = _resolve_model(options.model)
    if is_installed(name, options.data_dir):
        return model_dir(name, options.data_dir)
    if not options.download:
        raise ModelNotFoundError(
            f"The '{name}' model is not installed.",
            details={
                "model": name,
                "installed": installed_models(options.data_dir),
                "hint": "Download it first (download-model) or pass download=true.",
            },
        )

    def report(value: float, message: str) -> None:
        if emitter:
            emitter.progress("download", value, message, model=name)

    return download_model(name, data_dir=options.data_dir, on_progress=report, cancel=cancel)


def load_transcript(path: str | os.PathLike[str]) -> dict[str, Any]:
    """Read a transcript document written by :func:`transcribe`."""
    import json

    target = Path(path)
    if not target.is_file():
        raise InputError(f"Transcript not found: {target}")
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise InputError(f"Transcript is not valid JSON: {target}") from exc
    if not isinstance(data, dict) or "segments" not in data:
        raise InputError(f"Transcript has no segments: {target}")
    return data
