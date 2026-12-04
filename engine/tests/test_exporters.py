"""Subtitle and transcript exporters."""

from __future__ import annotations

import json
import re

import pytest

from aicaption_engine.errors import InputError
from aicaption_engine.exporters import (
    ExportOptions,
    _timestamp,
    _windows,
    cue_text,
    export,
    to_json,
    to_srt,
    to_transcript_text,
    to_txt,
    to_vtt,
    write_text,
)

MONEY = "\U0001f4b0"
TIMESTAMP = re.compile(r"^\d{2}:\d{2}:\d{2}[,.]\d{3} --> \d{2}:\d{2}:\d{2}[,.]\d{3}$")


@pytest.fixture
def cues(transcript, make_cues):
    return make_cues(transcript, "hormozi", style={"emoji": True})


def test_timestamps() -> None:
    assert _timestamp(0, ",") == "00:00:00,000"
    assert _timestamp(-1, ",") == "00:00:00,000"
    assert _timestamp(0.0004, ".") == "00:00:00.000"
    assert _timestamp(3661.5, ",") == "01:01:01,500"
    assert _timestamp(59.9996, ".") == "00:01:00.000"


def test_to_srt(cues) -> None:
    text = to_srt(cues)
    blocks = text.strip().split("\n\n")
    assert len(blocks) == len(cues["cues"])
    for number, block in enumerate(blocks, 1):
        lines = block.splitlines()
        assert lines[0] == str(number)
        assert TIMESTAMP.match(lines[1]), lines[1]
    assert f"million {MONEY}" in text  # the emoji follows its word
    assert text.endswith("\n")
    assert "\r" not in text


def test_windows_do_not_overlap(cues) -> None:
    windows = _windows(cues["cues"])
    assert len(windows) == len(cues["cues"])
    for (start, end), (next_start, _) in zip(windows, windows[1:]):
        assert start < end
        assert end <= next_start
    assert windows[-1][0] < windows[-1][1]


def test_windows_survive_degenerate_cues() -> None:
    cues = [{"start": 0.0, "end": 0.0}, {"start": 0.01, "end": 0.02}, {"start": 0.5, "end": 0.4}]
    windows = _windows(cues)
    assert all(end - start >= 0.05 - 1e-9 for start, end in windows)
    for (_, end), (start, _) in zip(windows, windows[1:]):
        assert end <= start


def test_to_vtt(cues) -> None:
    text = to_vtt(cues)
    assert text.startswith("WEBVTT\n\n")
    blocks = text.strip().split("\n\n")[1:]
    assert len(blocks) == len(cues["cues"])
    assert all(TIMESTAMP.match(block.splitlines()[0]) for block in blocks)
    assert "." in blocks[0].splitlines()[0] and "," not in blocks[0].splitlines()[0]


def test_to_txt(cues) -> None:
    lines = to_txt(cues).splitlines()
    assert len(lines) == len(cues["cues"])
    assert lines[0] == "We are going"
    assert f"million {MONEY} dollars today," in lines


def test_to_json_round_trips(cues) -> None:
    assert json.loads(to_json(cues)) == cues
    assert to_json(cues).endswith("\n")


def test_options(cues) -> None:
    stripped = to_srt(cues, ExportOptions(emoji=False))
    assert MONEY not in stripped
    assert "million dollars today," in stripped
    upper = to_txt(cues, ExportOptions(uppercase=True))
    assert upper.splitlines()[0] == "WE ARE GOING"
    assert to_srt(cues, ExportOptions(uppercase=True)).splitlines()[2] == "WE ARE GOING"


def test_cue_text_multiline_and_unspaced() -> None:
    cue = {
        "lines": [
            [{"text": "one", "emoji": MONEY}, {"text": "two"}],
            [{"text": "three"}],
        ]
    }
    assert cue_text(cue) == f"one {MONEY} two\nthree"
    assert cue_text(cue, options=ExportOptions(emoji=False)) == "one two\nthree"
    assert cue_text(cue, spaced=False) == f"one{MONEY}two\nthree"
    assert cue_text({"lines": [[{"text": "  "}]]}) == ""


def test_unspaced_script() -> None:
    cues = {
        "language": "ja",
        "cues": [
            {
                "start": 0.0,
                "end": 1.0,
                "lines": [[{"text": "こんにちは"}, {"text": "世界"}]],
            }
        ],
    }
    assert to_srt(cues).splitlines()[2] == "こんにちは世界"
    assert to_txt(cues) == "こんにちは世界\n"


def test_empty_documents() -> None:
    empty = {"version": 1, "language": "en", "cues": []}
    assert to_srt(empty) == ""
    assert to_vtt(empty) == "WEBVTT\n\n"
    assert to_txt(empty) == ""
    assert json.loads(to_json(empty)) == empty


def test_export_dispatch(cues) -> None:
    assert export(cues, "srt") == to_srt(cues)
    assert export(cues, ".SRT") == to_srt(cues)
    assert export(cues, "webvtt") == to_vtt(cues)
    assert export(cues, "text") == to_txt(cues)
    assert export(cues, "json") == to_json(cues)
    with pytest.raises(InputError) as info:
        export(cues, "doc")
    assert "srt" in info.value.details["available"]


def test_write_text(tmp_path) -> None:
    target = tmp_path / "nested" / "captions.srt"
    written = write_text(target, "héllo\n")
    assert written == len("héllo\n".encode("utf-8"))
    assert target.read_bytes() == "héllo\n".encode("utf-8")
    assert write_text(target, "") == 0


def test_to_transcript_text(transcript) -> None:
    text = to_transcript_text(transcript)
    assert text.startswith("We are going to make a million dollars today,")
    assert text.count("\n") == 1
    assert to_transcript_text({"segments": []}) == ""
    assert to_transcript_text({"segments": [{"text": "  "}, {"text": "hi"}]}) == "hi\n"
