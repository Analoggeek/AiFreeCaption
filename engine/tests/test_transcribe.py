"""Speech model catalogue and local model management.

Transcription itself needs Whisper weights, so it is not exercised here; the
tests only cover everything that works offline.
"""

from __future__ import annotations

import json
import threading

import pytest

from aicaption_engine.errors import CancelledError, InputError, ModelNotFoundError
from aicaption_engine.transcribe import (
    MODEL_CATALOG,
    MODEL_FILES,
    RECOMMENDED,
    TranscribeOptions,
    _ProgressTracker,
    _resolve_model,
    delete_model,
    download_model,
    installed_models,
    is_installed,
    list_models,
    load_transcript,
    model_dir,
    model_size_bytes,
    transcribe,
)


def _install(root, name: str) -> None:
    directory = model_dir(name, root)
    directory.mkdir(parents=True)
    for file in MODEL_FILES:
        (directory / file).write_bytes(b"x" * 10)


def test_catalogue() -> None:
    assert len(MODEL_CATALOG) == 16
    assert set(RECOMMENDED) <= set(MODEL_CATALOG)
    assert MODEL_CATALOG["base"] == ("Systran/faster-whisper-base", 145, False)
    assert MODEL_CATALOG["base.en"][2] is True
    assert all(size > 0 for _, size, _ in MODEL_CATALOG.values())
    assert set(MODEL_FILES) >= {"config.json", "model.bin", "tokenizer.json"}


def test_resolve_model() -> None:
    assert _resolve_model("tiny") == ("tiny", "Systran/faster-whisper-tiny")
    assert _resolve_model("org/name") == ("org--name", "org/name")
    with pytest.raises(ModelNotFoundError) as info:
        _resolve_model("gigantic")
    assert "base" in info.value.details["available"]


def test_list_models_empty(tmp_path) -> None:
    models = list_models(tmp_path)
    assert len(models) == len(MODEL_CATALOG)
    assert all(model["installed"] is False and model["sizeBytes"] == 0 for model in models)
    assert [model["id"] for model in models if model["recommended"]] == [
        name for name in MODEL_CATALOG if name in RECOMMENDED
    ]
    assert installed_models(tmp_path) == []
    assert model_dir("base", tmp_path) == tmp_path / "models" / "base"
    assert model_size_bytes("base", tmp_path) == 0


def test_installed_and_deleted(tmp_path) -> None:
    _install(tmp_path, "base")
    _install(tmp_path, "custom-model")
    assert is_installed("base", tmp_path)
    assert installed_models(tmp_path) == ["base", "custom-model"]
    models = {model["id"]: model for model in list_models(tmp_path)}
    assert models["base"]["installed"] is True
    assert models["base"]["sizeBytes"] == 4 * 10
    assert models["custom-model"]["repo"] is None
    assert models["small"]["installed"] is False
    freed = delete_model("base", tmp_path)
    assert freed == 40
    assert not is_installed("base", tmp_path)
    with pytest.raises(ModelNotFoundError):
        delete_model("base", tmp_path)


def test_incomplete_model_is_not_installed(tmp_path) -> None:
    directory = model_dir("base", tmp_path)
    directory.mkdir(parents=True)
    (directory / "config.json").write_text("{}", encoding="utf-8")
    assert not is_installed("base", tmp_path)
    assert installed_models(tmp_path) == []


def test_download_shortcuts(tmp_path) -> None:
    # Unknown names and cancelled downloads never touch the network.
    with pytest.raises(ModelNotFoundError):
        download_model("gigantic", data_dir=tmp_path)
    cancel = threading.Event()
    cancel.set()
    with pytest.raises(CancelledError):
        download_model("tiny", data_dir=tmp_path, cancel=cancel)
    # An installed model is returned as is.
    _install(tmp_path, "base")
    seen: list[tuple[float, str]] = []
    path = download_model("base", data_dir=tmp_path, on_progress=lambda value, message: seen.append((value, message)))
    assert path == model_dir("base", tmp_path)
    assert seen == [(1.0, "Already installed")]


def test_transcribe_requires_a_model(tmp_path, sample_video) -> None:
    with pytest.raises(InputError):
        transcribe(tmp_path / "nope.mp4")
    with pytest.raises(ModelNotFoundError) as info:
        transcribe(sample_video, TranscribeOptions(model="base", data_dir=str(tmp_path)))
    assert "download-model" in info.value.details["hint"]
    with pytest.raises(ModelNotFoundError):
        transcribe(sample_video, TranscribeOptions(model="gigantic", data_dir=str(tmp_path)))


def test_progress_tracker() -> None:
    seen: list[tuple[float, str]] = []
    tracker = _ProgressTracker(lambda value, message: seen.append((value, message)), expected_bytes=200)
    bar_class = tracker.tqdm_class()
    first = bar_class(total=100, desc="model.bin")
    first.update(50)
    assert seen[-1] == (0.25, "Downloading model")  # 50 of the 200 expected bytes
    second = bar_class(total=100, desc="tokenizer.json")
    second.update(25)
    assert seen[-1] == (0.375, "Downloading model")
    first.update(50)
    assert seen[-1] == (0.625, "Downloading model")
    assert all(0.0 <= value <= 1.0 for value, _ in seen)


def test_progress_never_goes_backwards() -> None:
    """Files start downloading one after another, so the total grows."""
    seen: list[float] = []
    tracker = _ProgressTracker(lambda value, message: seen.append(value))
    bar_class = tracker.tqdm_class()
    first = bar_class(total=100, desc="model.bin")
    first.update(50)
    second = bar_class(total=900, desc="tokenizer.json")
    second.update(100)
    first.update(50)
    second.update(900)
    assert seen == sorted(seen)
    assert seen[0] == 0.5 and seen[-1] == 1.0


def test_progress_tracker_without_callback() -> None:
    tracker = _ProgressTracker(None)
    bar = tracker.tqdm_class()(total=10, desc="x")
    bar.update(5)


def test_load_transcript(tmp_path, transcript) -> None:
    path = tmp_path / "transcript.json"
    path.write_text(json.dumps(transcript), encoding="utf-8")
    assert load_transcript(path) == transcript
    with pytest.raises(InputError):
        load_transcript(tmp_path / "missing.json")
    broken = tmp_path / "broken.json"
    broken.write_text("{", encoding="utf-8")
    with pytest.raises(InputError):
        load_transcript(broken)
    empty = tmp_path / "empty.json"
    empty.write_text(json.dumps({"version": 1}), encoding="utf-8")
    with pytest.raises(InputError):
        load_transcript(empty)
