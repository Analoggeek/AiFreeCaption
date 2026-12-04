#!/usr/bin/env python3
"""Write shared/test-vectors/grouping.json.

The grouping algorithm exists twice: in Python (engine/aicaption_engine/
segments.py) and in TypeScript (desktop/src/lib/captions/grouping.ts), so the
desktop app can regroup words instantly while the user types.  Both are
checked against the vectors this script writes, which is how they are kept
identical.

Run from the repository root:

    python tools/make_test_vectors.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "engine"))

from aicaption_engine.segments import group_words, normalize_words, split_lines  # noqa: E402
from aicaption_engine.styles import Grouping, load_style_library  # noqa: E402

WORDS = [
    ("We", 0.00, 0.22), ("are", 0.22, 0.40), ("going", 0.40, 0.62), ("to", 0.62, 0.72),
    ("make", 0.72, 0.92), ("a", 0.92, 1.02), ("million", 1.02, 1.40), ("dollars", 1.40, 1.85),
    ("today,", 1.85, 2.25), ("and", 2.60, 2.80), ("it", 2.80, 2.95), ("works.", 2.95, 3.60),
    ("This", 3.90, 4.10), ("changes", 4.10, 4.50), ("everything", 4.50, 5.10), ("right", 5.10, 5.40),
    ("now", 5.40, 5.80),
]

LONG = [
    ("The", 0.0, 0.2), ("quick", 0.2, 0.5), ("brown", 0.5, 0.8), ("fox", 0.8, 1.1),
    ("jumps", 1.1, 1.4), ("over", 1.4, 1.7), ("the", 1.7, 1.9), ("lazy", 1.9, 2.3),
    ("dog,", 2.3, 2.8), ("and", 3.6, 3.8), ("then", 3.8, 4.1), ("runs", 4.1, 4.5),
    ("away", 4.5, 4.9), ("into", 4.9, 5.2), ("the", 5.2, 5.4), ("forest.", 5.4, 6.0),
]

HINDI = [
    ("आज", 0.0, 0.3), ("हम", 0.3, 0.5), ("एक", 0.5, 0.7), ("नया", 0.7, 1.0), ("वीडियो", 1.0, 1.5),
    ("बनाने", 1.5, 1.9), ("वाले", 1.9, 2.2), ("हैं,", 2.2, 2.6), ("और", 2.6, 2.8), ("यह", 2.8, 3.0),
    ("बहुत", 3.0, 3.4), ("आसान", 3.4, 3.8), ("है।", 3.8, 4.2),
]

MESSY = [
    {"text": "Hello", "start": 0.0, "end": 0.4},
    {"text": ",", "start": 0.4, "end": 0.45},
    {"text": "world", "start": 0.3, "end": 0.9},
    {"text": "again", "start": 0.9, "end": 0.9},
    {"text": "   ", "start": 1.0, "end": 1.1},
    {"text": "and", "start": 1.2, "end": 1.4},
    {"text": "again.", "start": 1.4, "end": 1.9},
]


def as_words(rows: list[tuple[str, float, float]]) -> list[dict]:
    return [{"text": text, "start": start, "end": end} for text, start, end in rows]


def expected(words: list[dict], grouping: Grouping) -> list[dict]:
    cues = []
    for cue_words in group_words(words, grouping):
        lines = split_lines(cue_words, grouping)
        cues.append(
            {
                "start": round(cue_words[0]["start"], 3),
                "end": round(cue_words[-1]["end"], 3),
                "lines": [[word["text"] for word in line] for line in lines],
            }
        )
    return cues


def main() -> int:
    library = load_style_library(ROOT / "shared")
    cases: list[dict] = []

    def add(name: str, words: list[dict], grouping: Grouping) -> None:
        cases.append(
            {
                "name": name,
                "grouping": grouping.to_dict(),
                "words": words,
                "cues": expected(words, grouping),
            }
        )

    for preset in library.presets:
        add(f"preset-{preset.id}", as_words(WORDS), preset.grouping)
    base = library.default_grouping
    add("one-word", as_words(WORDS), Grouping.from_dict({"maxWords": 1}, base=base).validated())
    add("two-words", as_words(WORDS), Grouping.from_dict({"maxWords": 2}, base=base).validated())
    add("five-words", as_words(WORDS), Grouping.from_dict({"maxWords": 5}, base=base).validated())
    add("no-balance", as_words(WORDS), Grouping.from_dict({"maxWords": 3, "balance": False}, base=base).validated())
    add("two-lines", as_words(LONG), Grouping.from_dict({"maxWords": 6, "maxLines": 2, "maxChars": 24}, base=base).validated())
    add("three-lines", as_words(LONG), Grouping.from_dict({"maxWords": 9, "maxLines": 3, "maxChars": 20}, base=base).validated())
    add("sentence-mode", as_words(LONG), Grouping.from_dict({"mode": "sentence", "maxWords": 12, "maxLines": 2, "maxChars": 30}, base=base).validated())
    add("short-duration", as_words(LONG), Grouping.from_dict({"maxWords": 8, "maxDuration": 1.5, "balance": False}, base=base).validated())
    add("no-punctuation-breaks", as_words(LONG), Grouping.from_dict({"maxWords": 8, "breakOnPunctuation": False, "breakOnPause": 0.0}, base=base).validated())
    add("long-pause", as_words(LONG), Grouping.from_dict({"maxWords": 8, "breakOnPause": 1.5}, base=base).validated())
    add("hindi", as_words(HINDI), Grouping.from_dict({"maxWords": 4, "maxChars": 18}, base=base).validated())
    add("hindi-two-lines", as_words(HINDI), Grouping.from_dict({"maxWords": 6, "maxLines": 2, "maxChars": 16}, base=base).validated())
    add("messy-timings", normalize_words(MESSY), Grouping.from_dict({"maxWords": 3}, base=base).validated())
    add("empty", [], base)

    document = {
        "$comment": (
            "Grouping test vectors shared by the Python engine and the TypeScript "
            "port in the desktop app. Regenerate with tools/make_test_vectors.py."
        ),
        "version": 1,
        "cases": cases,
    }
    target = ROOT / "shared" / "test-vectors" / "grouping.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {target.relative_to(ROOT)} with {len(cases)} cases")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
