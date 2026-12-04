"""The JSON-lines event stream."""

from __future__ import annotations

import io
import json
from pathlib import Path

import pytest

from aicaption_engine.errors import InputError, StyleError
from aicaption_engine.events import Emitter


def test_json_lines() -> None:
    out, err = io.StringIO(), io.StringIO()
    emitter = Emitter(stream=out, err_stream=err)
    emitter.progress("render", 0.5, "half", frame=12)
    emitter.result({"ok": 1})
    emitter.warn("careful", code="X")
    emitter.error(InputError("bad"))
    emitter.error(RuntimeError("boom"))
    emitter.log("hello")
    events = [json.loads(line) for line in out.getvalue().splitlines()]
    assert [event["type"] for event in events] == ["progress", "result", "warning", "error", "error"]
    assert events[0]["progress"] == 0.5
    assert events[0]["stage"] == "render"
    assert events[0]["message"] == "half"
    assert events[0]["frame"] == 12
    assert events[0]["elapsedMs"] >= 0
    assert events[1]["ok"] is True
    assert events[1]["data"] == {"ok": 1}
    assert events[1]["version"]
    assert events[2]["code"] == "X" and events[2]["message"] == "careful"
    assert events[3]["code"] == "INPUT_ERROR"
    assert events[3]["ok"] is False
    assert events[3]["message"] == "bad"
    assert events[4]["code"] == "UNEXPECTED_ERROR"
    assert "hello" in err.getvalue()


def test_progress_is_clamped() -> None:
    out = io.StringIO()
    emitter = Emitter(stream=out, err_stream=io.StringIO())
    emitter.progress("x", -1.0)
    emitter.progress("x", 2.0)
    emitter.progress("x", 1 / 3)
    values = [json.loads(line)["progress"] for line in out.getvalue().splitlines()]
    assert values == [0.0, 1.0, 0.3333]


def test_error_details() -> None:
    out = io.StringIO()
    Emitter(stream=out, err_stream=io.StringIO()).error(
        StyleError("nope", details={"available": ["a", "b"]})
    )
    event = json.loads(out.getvalue())
    assert event["code"] == "STYLE_ERROR"
    assert event["details"] == {"available": ["a", "b"]}


def test_human_mode() -> None:
    out, err = io.StringIO(), io.StringIO()
    emitter = Emitter(json_mode=False, stream=out, err_stream=err)
    emitter.progress("render", 0.5)
    emitter.result({"a": 1})
    emitter.error(InputError("bad"))
    emitter.log("note")
    assert "render: 50%" in err.getvalue()
    assert "note" in err.getvalue()
    assert "error: INPUT_ERROR: bad" in err.getvalue()
    payload = json.loads(out.getvalue())
    assert payload["type"] == "result" and payload["data"] == {"a": 1}


def test_quiet() -> None:
    out, err = io.StringIO(), io.StringIO()
    emitter = Emitter(quiet=True, stream=out, err_stream=err)
    emitter.log("hidden")
    emitter.warn("still reported")
    emitter.progress("render", 0.5)
    assert err.getvalue() == ""
    events = [json.loads(line) for line in out.getvalue().splitlines()]
    assert [event["type"] for event in events] == ["warning", "progress"]


def test_unserialisable_values() -> None:
    out = io.StringIO()
    Emitter(stream=out, err_stream=io.StringIO()).result({"s": {1, 2}, "p": Path("/x"), "t": (1, 2)})
    data = json.loads(out.getvalue())["data"]
    assert sorted(data["s"]) == [1, 2]
    assert data["p"] == "/x"
    assert data["t"] == [1, 2]


def test_non_ascii_is_not_escaped() -> None:
    out = io.StringIO()
    Emitter(stream=out, err_stream=io.StringIO()).result({"text": "नमस्ते 💰"})
    assert "नमस्ते 💰" in out.getvalue()


def test_broken_pipe_is_ignored() -> None:
    class Broken(io.StringIO):
        def write(self, text: str) -> int:  # pragma: no cover - trivial
            raise BrokenPipeError

    emitter = Emitter(stream=Broken(), err_stream=io.StringIO())
    emitter.progress("x", 0.5)
    emitter.result({"a": 1})
