"""Word list clean-up, grouping, line wrapping, emphasis and emoji."""

from __future__ import annotations

import json

import pytest

from aicaption_engine.segments import (
    build_cues,
    flatten_words,
    group_words,
    is_emphasized,
    is_filler,
    lookup_emoji,
    lookup_keys,
    normalize_words,
    split_lines,
    strip_punctuation,
)
from aicaption_engine.styles import Grouping

from conftest import ROOT


def test_grouping_vectors(library) -> None:
    """The shared vectors are the contract with the TypeScript port."""
    path = ROOT / "shared" / "test-vectors" / "grouping.json"
    if not path.is_file():
        pytest.skip("test vectors are not generated")
    document = json.loads(path.read_text(encoding="utf-8"))
    for case in document["cases"]:
        grouping = Grouping.from_dict(case["grouping"]).validated()
        words = [dict(word) for word in case["words"]]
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
        assert cues == case["cues"], case["name"]


def test_vectors_are_present_and_sane() -> None:
    path = ROOT / "shared" / "test-vectors" / "grouping.json"
    if not path.is_file():
        pytest.skip("test vectors are not generated")
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["version"] == 1
    assert len(data["cases"]) >= 20
    names = [case["name"] for case in data["cases"]]
    assert len(names) == len(set(names))
    for case in data["cases"]:
        grouped = [word for cue in case["cues"] for line in cue["lines"] for word in line]
        assert len(grouped) == len({id(word) for word in grouped})


def test_normalize_words_merges_punctuation_and_repairs_timings() -> None:
    words = normalize_words(
        [
            {"text": "Hello", "start": 0.0, "end": 0.4},
            {"text": ",", "start": 0.4, "end": 0.45},
            {"text": "world", "start": 0.3, "end": 0.9},
            {"text": "again", "start": 0.9, "end": 0.9},
            {"text": "   ", "start": 1.0, "end": 1.1},
            {"text": "ok", "start": 1.2, "end": 1.4},
        ]
    )
    assert [word["text"] for word in words] == ["Hello,", "world", "again", "ok"]
    assert words[0]["end"] == pytest.approx(0.45)
    assert words[1]["start"] >= words[0]["end"]
    assert words[2]["end"] > words[2]["start"]
    for previous, current in zip(words, words[1:]):
        assert previous["end"] <= current["start"]


def test_normalize_words_clamps_to_duration() -> None:
    words = normalize_words([{"text": "late", "start": 9.0, "end": 12.0}], duration=10.0)
    assert words[0]["start"] == 9.0
    assert words[0]["end"] == 10.0


def test_flatten_words_without_word_timestamps() -> None:
    words = flatten_words(
        {"duration": 4.0, "segments": [{"start": 0.0, "end": 4.0, "text": "one two three four"}]}
    )
    assert [word["text"] for word in words] == ["one", "two", "three", "four"]
    assert words[0]["start"] == 0.0
    assert words[-1]["end"] == pytest.approx(4.0)
    for previous, current in zip(words, words[1:]):
        assert previous["end"] <= current["start"]


def test_group_words_respects_limits() -> None:
    words = [{"text": f"w{i}", "start": i * 0.2, "end": i * 0.2 + 0.2} for i in range(10)]
    grouping = Grouping(max_words=3, max_chars=40, max_lines=1, max_duration=10, balance=False)
    cues = group_words(words, grouping)
    assert [len(cue) for cue in cues] == [3, 3, 3, 1]
    assert [word["text"] for cue in cues for word in cue] == [word["text"] for word in words]


def test_group_words_breaks_on_sentence_and_pause() -> None:
    words = [
        {"text": "Stop.", "start": 0.0, "end": 0.3},
        {"text": "Go", "start": 0.3, "end": 0.5},
        {"text": "now", "start": 2.0, "end": 2.3},
    ]
    grouping = Grouping(max_words=5, max_chars=40, max_lines=1, max_duration=10, break_on_pause=0.6, balance=False)
    cues = group_words(words, grouping)
    assert [[word["text"] for word in cue] for cue in cues] == [["Stop."], ["Go"], ["now"]]


def test_group_words_never_loses_or_duplicates_words() -> None:
    words = [
        {"text": text, "start": index * 0.3, "end": index * 0.3 + 0.25}
        for index, text in enumerate(
            "This is a long sentence, with commas; and more words. Another one follows here!".split()
        )
    ]
    for max_words in range(1, 7):
        for balance in (False, True):
            grouping = Grouping(max_words=max_words, max_chars=24, max_lines=2, max_duration=2.5, balance=balance)
            cues = group_words([dict(word) for word in words], grouping)
            flat = [word["text"] for cue in cues for word in cue]
            assert flat == [word["text"] for word in words]
            assert all(1 <= len(cue) <= max_words for cue in cues)


def test_split_lines_balances() -> None:
    words = [
        {"text": text, "start": 0.0, "end": 0.1}
        for text in ("The", "quick", "brown", "fox,", "jumps", "over")
    ]
    lines = split_lines(words, Grouping(max_words=6, max_chars=14, max_lines=2))
    assert [[word["text"] for word in line] for line in lines] == [
        ["The", "quick", "brown"],
        ["fox,", "jumps", "over"],
    ]


def test_split_lines_prefers_punctuation() -> None:
    # "aaaa bbbb" (9) against "cc, dddddddd" (12) is the most balanced split,
    # but breaking after the comma costs only one more character.
    words = [
        {"text": text, "start": 0.0, "end": 0.1}
        for text in ("aaaa", "bbbb", "cc,", "dddddddd")
    ]
    lines = split_lines(words, Grouping(max_words=6, max_chars=10, max_lines=2))
    assert [[word["text"] for word in line] for line in lines] == [
        ["aaaa", "bbbb", "cc,"],
        ["dddddddd"],
    ]


def test_split_lines_single_line() -> None:
    words = [{"text": "short", "start": 0.0, "end": 0.1}, {"text": "cue", "start": 0.1, "end": 0.2}]
    assert split_lines(words, Grouping(max_words=6, max_chars=30, max_lines=2)) == [words]
    assert split_lines(words, Grouping(max_words=6, max_chars=4, max_lines=1)) == [words]


def test_build_cues_decorates_words(transcript, library, lexicon) -> None:
    grouping = library.resolve_grouping("hormozi")
    cues = build_cues(
        transcript, grouping, language="en", emphasis=True, emoji=True, lexicon=lexicon
    )
    assert cues["version"] == 1
    assert cues["language"] == "en"
    words = [word for cue in cues["cues"] for line in cue["lines"] for word in line]
    assert [word["text"] for word in words] == [word for word, _, _ in __import__("conftest").WORDS]
    assert all("start" in word and "end" in word and "i" in word for word in words)
    assert any(word["emphasis"] for word in words)  # "million" is a power word
    assert sum(1 for word in words if word["emoji"]) >= 2
    for cue in cues["cues"]:
        assert cue["start"] <= cue["end"]
        emojis = [word for line in cue["lines"] for word in line if word["emoji"]]
        assert len(emojis) <= lexicon.max_emoji_per_cue
    assert all(word["i"] == position for position, word in enumerate(words[: len(cues["cues"][0]["lines"][0])]))


def test_build_cues_without_emoji_or_emphasis(transcript, library, lexicon) -> None:
    cues = build_cues(
        transcript, library.default_grouping, language="en", emphasis=False, emoji=False, lexicon=lexicon
    )
    words = [word for cue in cues["cues"] for line in cue["lines"] for word in line]
    assert not any(word["emphasis"] or word["emoji"] for word in words)


def test_build_cues_can_hide_fillers(library, lexicon) -> None:
    transcript = {
        "language": "en",
        "duration": 2.0,
        "segments": [
            {
                "start": 0.0,
                "end": 2.0,
                "text": "um this is uh great",
                "words": [
                    {"text": "um", "start": 0.0, "end": 0.3},
                    {"text": "this", "start": 0.3, "end": 0.6},
                    {"text": "is", "start": 0.6, "end": 0.8},
                    {"text": "uh", "start": 0.8, "end": 1.1},
                    {"text": "great", "start": 1.1, "end": 1.6},
                ],
            }
        ],
    }
    cues = build_cues(
        transcript, library.default_grouping, language="en", hide_fillers=True, lexicon=lexicon
    )
    text = " ".join(word["text"] for cue in cues["cues"] for line in cue["lines"] for word in line)
    assert text.split() == ["this", "is", "great"]


def test_lexicon_helpers(lexicon) -> None:
    assert strip_punctuation('"Hello,"') == "Hello"
    assert lookup_keys("dollars,")[0] == "dollars"
    assert "dollar" in lookup_keys("dollars")
    assert lookup_keys("...") == []
    assert is_emphasized("100", "en", lexicon)
    assert is_emphasized("$99", "en", lexicon)
    assert is_emphasized("million", "en", lexicon)
    assert not is_emphasized("table", "en", lexicon)
    assert lookup_emoji("million", "en", lexicon) == "\U0001f4b0"
    assert lookup_emoji("nothing", "en", lexicon) is None
    assert is_filler("Um,", "en", lexicon)
    assert not is_filler("we", "en", lexicon)


def test_hindi_lexicon(lexicon) -> None:
    assert lookup_emoji("पैसा", "hi", lexicon) == "\U0001f4b0"
    assert is_emphasized("पैसा", "hi", lexicon)
    assert not is_emphasized("बनाने", "hi", lexicon)


def test_every_emoji_is_drawable(shared_dir, lexicon, fontbook) -> None:
    """Every value in shared/emoji.json must exist in the bundled emoji font."""
    from fontTools.ttLib import TTFont

    emoji_font = fontbook.emoji()
    assert emoji_font is not None
    cmap = TTFont(emoji_font.path).getBestCmap()
    for language, table in lexicon.emoji.items():
        for key, value in table.items():
            assert value, (language, key)
            assert ord(value[0]) in cmap, (language, key, value)


def test_lexicon_falls_back_to_empty(monkeypatch) -> None:
    import aicaption_engine.segments as segments

    monkeypatch.setattr(segments, "find_shared_dir", lambda _directory=None: None)
    segments.load_lexicon.cache_clear()
    try:
        empty = segments.load_lexicon()
    finally:
        segments.load_lexicon.cache_clear()
    assert empty.power == {} and empty.emoji == {}
    assert not is_emphasized("million", "en", empty)
    assert lookup_emoji("million", "en", empty) is None
    assert not is_filler("um", "en", empty)
