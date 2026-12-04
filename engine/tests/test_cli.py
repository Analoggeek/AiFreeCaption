"""The command-line interface and its JSON-lines protocol."""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from aicaption_engine import __version__
from aicaption_engine.cli import build_parser, main

from conftest import ENGINE


def run_cli(argv: list[str], monkeypatch) -> tuple[int, list[dict[str, Any]], str]:
    out, err = io.StringIO(), io.StringIO()
    monkeypatch.setattr(sys, "stdout", out)
    monkeypatch.setattr(sys, "stderr", err)
    code = main(argv)
    events = [json.loads(line) for line in out.getvalue().splitlines() if line.strip()]
    return code, events, err.getvalue()


@pytest.fixture
def transcript_file(tmp_path, transcript) -> Path:
    path = tmp_path / "transcript.json"
    path.write_text(json.dumps(transcript), encoding="utf-8")
    return path


def test_version(capsys) -> None:
    with pytest.raises(SystemExit) as info:
        main(["--version"])
    assert info.value.code == 0
    assert capsys.readouterr().out.strip() == f"aicaption-engine {__version__}"


def test_parser_lists_every_command() -> None:
    parser = build_parser()
    actions = [action for action in parser._actions if getattr(action, "choices", None) and action.dest == "command"]
    assert actions
    assert set(actions[0].choices) == {
        "info", "styles", "fonts", "models", "download-model", "delete-model", "probe",
        "transcribe", "cues", "layout", "export", "render", "still",
    }


def test_styles(monkeypatch, shared_dir) -> None:
    code, events, _ = run_cli(["styles", "--shared-dir", str(shared_dir)], monkeypatch)
    assert code == 0
    assert [event["type"] for event in events] == ["result"]
    data = events[0]["data"]
    assert len(data["styles"]) >= 10
    assert {"style", "grouping"} <= set(data["defaults"])


def test_global_options_work_on_both_sides(monkeypatch, shared_dir) -> None:
    before = run_cli(["--shared-dir", str(shared_dir), "styles"], monkeypatch)[1]
    after = run_cli(["styles", "--shared-dir", str(shared_dir)], monkeypatch)[1]
    default = run_cli(["styles"], monkeypatch)[1]  # found next to the engine
    assert before == after == default


def test_info_and_fonts(monkeypatch, shared_dir, tmp_path, ffmpeg) -> None:
    code, events, _ = run_cli(
        ["info", "--shared-dir", str(shared_dir), "--data-dir", str(tmp_path), "--ffmpeg", ffmpeg], monkeypatch
    )
    assert code == 0
    data = events[-1]["data"]
    assert data["version"] == __version__
    assert data["fonts"] >= 30
    assert data["models"] == []
    assert data["ffmpeg"]["path"] == ffmpeg
    code, events, _ = run_cli(["fonts", "--shared-dir", str(shared_dir)], monkeypatch)
    assert code == 0
    assert len(events[-1]["data"]["fonts"]) == data["fonts"]


def test_models(monkeypatch, tmp_path) -> None:
    code, events, _ = run_cli(["models", "--data-dir", str(tmp_path)], monkeypatch)
    assert code == 0
    models = events[-1]["data"]["models"]
    assert len(models) == 16
    assert all(model["installed"] is False for model in models)
    assert any(model["recommended"] for model in models)
    assert events[-1]["data"]["dir"] == str(tmp_path / "models")


def test_cues(monkeypatch, shared_dir, transcript_file) -> None:
    code, events, _ = run_cli(
        ["cues", "--transcript", str(transcript_file), "--style", "hormozi", "--emoji",
         "--shared-dir", str(shared_dir)],
        monkeypatch,
    )
    assert code == 0
    assert [event["type"] for event in events] == ["progress", "progress", "result"]
    assert events[0]["stage"] == "cues"
    data = events[-1]["data"]
    assert data["style"]["emoji"] is True
    assert data["grouping"]["maxWords"] == 3
    words = [word for cue in data["cues"]["cues"] for line in cue["lines"] for word in line]
    assert [word["text"] for word in words][:3] == ["We", "are", "going"]
    assert any(word["emoji"] for word in words)


def test_cues_overrides(monkeypatch, shared_dir, transcript_file) -> None:
    code, events, _ = run_cli(
        ["cues", "--transcript", str(transcript_file), "--style", "hormozi", "--no-emoji",
         "--style-json", '{"size": 80, "animation": "karaoke"}',
         "--grouping-json", '{"maxWords": 2}',
         "--shared-dir", str(shared_dir)],
        monkeypatch,
    )
    assert code == 0
    data = events[-1]["data"]
    assert data["style"]["size"] == 80
    assert data["style"]["animation"] == "karaoke"
    assert data["style"]["emoji"] is False
    assert data["grouping"]["maxWords"] == 2
    assert all(len(cue["lines"][0]) <= 2 for cue in data["cues"]["cues"])


def test_style_file(monkeypatch, shared_dir, transcript_file, tmp_path) -> None:
    style_file = tmp_path / "style.json"
    style_file.write_text(json.dumps({"uppercase": False}), encoding="utf-8")
    grouping_file = tmp_path / "grouping.json"
    grouping_file.write_text(json.dumps({"maxWords": 1}), encoding="utf-8")
    code, events, _ = run_cli(
        ["cues", "--transcript", str(transcript_file), "--style-file", str(style_file),
         "--grouping-file", str(grouping_file), "--shared-dir", str(shared_dir)],
        monkeypatch,
    )
    assert code == 0
    data = events[-1]["data"]
    assert data["style"]["uppercase"] is False
    assert all(len(cue["lines"][0]) == 1 for cue in data["cues"]["cues"])


def test_layout(monkeypatch, shared_dir, transcript_file) -> None:
    code, events, _ = run_cli(
        ["layout", "--transcript", str(transcript_file), "--style", "bounce", "--emoji",
         "--width", "1280", "--height", "720", "--shared-dir", str(shared_dir)],
        monkeypatch,
    )
    assert code == 0
    layout = events[-1]["data"]["layout"]
    assert (layout["width"], layout["height"]) == (1280, 720)
    assert layout["scale"] == pytest.approx(720 / 1080, abs=1e-4)
    assert layout["cues"]
    assert {"text", "cx", "baseline", "width"} <= set(layout["cues"][0]["words"][0])


@pytest.mark.parametrize("fmt", ["srt", "vtt", "txt", "json", "ass"])
def test_export(monkeypatch, shared_dir, transcript_file, tmp_path, fmt) -> None:
    target = tmp_path / f"captions.{fmt}"
    code, events, _ = run_cli(
        ["export", "--transcript", str(transcript_file), "--style", "hormozi", "--emoji",
         "--format", fmt, "--out", str(target), "--shared-dir", str(shared_dir)],
        monkeypatch,
    )
    assert code == 0
    assert target.is_file()
    assert events[-1]["data"]["bytes"] == target.stat().st_size
    text = target.read_text(encoding="utf-8")
    if fmt == "srt":
        assert text.startswith("1\n00:00:00,000 --> ")
    elif fmt == "vtt":
        assert text.startswith("WEBVTT")
    elif fmt == "ass":
        assert "[Events]" in text and "Dialogue:" in text
    elif fmt == "json":
        assert json.loads(text)["cues"]
    else:
        assert text.splitlines()[0] == "We are going"


def test_export_options(monkeypatch, shared_dir, transcript_file, tmp_path) -> None:
    target = tmp_path / "captions.srt"
    run_cli(
        ["export", "--transcript", str(transcript_file), "--style", "hormozi", "--emoji",
         "--strip-emoji", "--uppercase", "--format", "srt", "--out", str(target),
         "--shared-dir", str(shared_dir)],
        monkeypatch,
    )
    text = target.read_text(encoding="utf-8")
    assert "WE ARE GOING" in text
    assert "\U0001f4b0" not in text


def test_probe(monkeypatch, sample_video) -> None:
    code, events, _ = run_cli(["probe", str(sample_video)], monkeypatch)
    assert code == 0
    assert events[-1]["data"]["width"] == 320
    code, events, _ = run_cli(["probe", "/no/such/video.mp4"], monkeypatch)
    assert code == 1
    assert events[-1]["code"] == "INPUT_ERROR"


def test_still(monkeypatch, shared_dir, transcript_file, tmp_path, ffmpeg) -> None:
    from PIL import Image

    target = tmp_path / "still.png"
    code, events, _ = run_cli(
        ["still", "--transcript", str(transcript_file), "--style", "hormozi", "--emoji",
         "--time", "1.15", "--out", str(target), "--transparent", "--width", "640", "--height", "360",
         "--shared-dir", str(shared_dir), "--ffmpeg", ffmpeg],
        monkeypatch,
    )
    assert code == 0
    assert events[-1]["data"]["transparent"] is True
    image = Image.open(target)
    assert image.size == (640, 360)
    assert image.getchannel("A").getbbox() is not None


def test_render(monkeypatch, shared_dir, transcript_file, sample_video, tmp_path, ffmpeg) -> None:
    target = tmp_path / "out.mp4"
    code, events, _ = run_cli(
        ["render", "--input", str(sample_video), "--transcript", str(transcript_file),
         "--style", "hormozi", "--emoji", "--out", str(target), "--preset", "ultrafast",
         "--shared-dir", str(shared_dir), "--ffmpeg", ffmpeg],
        monkeypatch,
    )
    assert code == 0
    assert target.is_file()
    stages = [event["stage"] for event in events if event["type"] == "progress"]
    assert "cues" in stages and "render" in stages
    assert events[-1]["data"]["emojiSprites"] >= 1


@pytest.mark.parametrize(
    ("argv", "code_name"),
    [
        (["cues", "--style", "nope"], "STYLE_ERROR"),
        (["cues", "--style-json", "{", "--style", "hormozi"], "INPUT_ERROR"),
        (["cues", "--style-json", "[1]", "--style", "hormozi"], "INPUT_ERROR"),
        (["cues", "--style-json", '{"colour": 1}', "--style", "hormozi"], "STYLE_ERROR"),
        (["cues", "--grouping-json", '{"maxWordz": 1}', "--style", "hormozi"], "STYLE_ERROR"),
        (["cues", "--transcript", "/no/such/transcript.json"], "INPUT_ERROR"),
        (["probe", "/no/such/video.mp4"], "INPUT_ERROR"),
    ],
)
def test_engine_errors(monkeypatch, shared_dir, transcript_file, argv, code_name) -> None:
    full = [*argv, "--shared-dir", str(shared_dir)]
    if "cues" in argv and "--transcript" not in argv:
        full = [*full, "--transcript", str(transcript_file)]
    code, events, _ = run_cli(full, monkeypatch)
    assert code == 1
    assert events[-1]["type"] == "error"
    assert events[-1]["code"] == code_name


def test_conflicting_overrides(monkeypatch, shared_dir, transcript_file, tmp_path) -> None:
    style_file = tmp_path / "style.json"
    style_file.write_text("{}", encoding="utf-8")
    code, events, _ = run_cli(
        ["cues", "--transcript", str(transcript_file), "--style-json", "{}", "--style-file", str(style_file),
         "--shared-dir", str(shared_dir)],
        monkeypatch,
    )
    assert code == 1
    assert events[-1]["code"] == "INPUT_ERROR"


def test_transcribe_without_model(monkeypatch, sample_video, tmp_path) -> None:
    code, events, _ = run_cli(
        ["transcribe", str(sample_video), "--data-dir", str(tmp_path)], monkeypatch
    )
    assert code == 1
    assert events[-1]["code"] == "MODEL_NOT_FOUND"
    code, events, _ = run_cli(
        ["transcribe", str(sample_video), "--model", "gigantic", "--data-dir", str(tmp_path)], monkeypatch
    )
    assert code == 1
    assert events[-1]["code"] == "MODEL_NOT_FOUND"


def test_delete_missing_model(monkeypatch, tmp_path) -> None:
    code, events, _ = run_cli(["delete-model", "base", "--data-dir", str(tmp_path)], monkeypatch)
    assert code == 1
    assert events[-1]["code"] == "MODEL_NOT_FOUND"


def test_unexpected_error(monkeypatch, shared_dir) -> None:
    def boom(*args, **kwargs):
        raise RuntimeError("kaboom")

    monkeypatch.setattr("aicaption_engine.styles.load_style_library", boom)
    code, events, err = run_cli(["styles", "--shared-dir", str(shared_dir), "--quiet"], monkeypatch)
    assert code == 2
    assert events[-1]["code"] == "UNEXPECTED_ERROR"
    assert "kaboom" in events[-1]["message"]


def test_human_mode(monkeypatch, shared_dir, transcript_file) -> None:
    out, err = io.StringIO(), io.StringIO()
    monkeypatch.setattr(sys, "stdout", out)
    monkeypatch.setattr(sys, "stderr", err)
    code = main(
        ["--human", "cues", "--transcript", str(transcript_file), "--style", "hormozi",
         "--shared-dir", str(shared_dir)]
    )
    assert code == 0
    assert "cues: 100%" in err.getvalue()
    payload = json.loads(out.getvalue())  # the result is still valid JSON
    assert payload["type"] == "result"
    assert payload["data"]["cues"]["cues"]


def test_subprocess_protocol(shared_dir, transcript_file, tmp_path) -> None:
    """The engine as the desktop app starts it: one JSON object per line."""
    env = dict(os.environ)
    env["PYTHONPATH"] = str(ENGINE)
    env.pop("AICAPTION_SHARED_DIR", None)
    command = [
        sys.executable, "-m", "aicaption_engine.cli",
        "export", "--transcript", str(transcript_file), "--style", "mrbeast", "--emoji",
        "--format", "srt", "--out", str(tmp_path / "captions.srt"),
        "--shared-dir", str(shared_dir),
    ]
    result = subprocess.run(command, capture_output=True, text=True, env=env, timeout=120)
    assert result.returncode == 0, result.stderr
    events = [json.loads(line) for line in result.stdout.splitlines()]
    assert events[-1]["type"] == "result"
    assert events[-1]["ok"] is True
    assert (tmp_path / "captions.srt").is_file()

    result = subprocess.run(
        [sys.executable, "-m", "aicaption_engine.cli", "--version"],
        capture_output=True, text=True, env=env, timeout=60,
    )
    assert result.stdout.strip() == f"aicaption-engine {__version__}"
