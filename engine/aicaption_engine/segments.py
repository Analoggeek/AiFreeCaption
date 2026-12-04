"""Turning a word-level transcript into caption cues.

The algorithm in this module is mirrored, line for line, by
``desktop/src/lib/captions/grouping.ts`` so the desktop app can regroup words
instantly while typing and still produce exactly what the engine renders.  Both
implementations are checked against ``shared/test-vectors/grouping.json``.

Pipeline:

1. flatten the transcript into a clean word list (merge stray punctuation,
   repair overlapping or zero-length timings),
2. optionally hide filler words,
3. group words into cues (by word count, length, duration, punctuation, pauses)
   and balance short orphan cues,
4. wrap a cue into at most ``maxLines`` balanced lines,
5. tag emphasis words and attach at most one emoji per cue.
"""

from __future__ import annotations

import json
import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable

from .fonts import base_language
from .paths import find_shared_dir
from .styles import Grouping

SENTENCE_END = frozenset(".!?।。？！…")
CLAUSE_END = frozenset(",;:،؛、，；：")
CURRENCY = frozenset("$€£₹¥₩₽₺₫฿")
PERCENT = frozenset("%٪")
MIN_WORD_DURATION = 0.04
MAX_EMOJI_PER_CUE = 1

# Word endings tried when looking a word up in the keyword / emoji dictionaries.
_ENGLISH_SUFFIXES = ("'s", "s", "es", "ing", "ed", "er")


# ---------------------------------------------------------------------------
# Lexicon (keywords + emoji)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Lexicon:
    power: dict[str, frozenset[str]]
    fillers: dict[str, frozenset[str]]
    emoji: dict[str, dict[str, str]]
    max_emoji_per_cue: int = MAX_EMOJI_PER_CUE


_EMPTY_LEXICON = Lexicon({}, {}, {})


@lru_cache(maxsize=4)
def load_lexicon(shared_dir: str | None = None) -> Lexicon:
    directory = find_shared_dir(shared_dir)
    if directory is None:
        return _EMPTY_LEXICON

    def read(name: str) -> dict[str, Any]:
        path = directory / name
        if not path.is_file():
            return {}
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:  # pragma: no cover - corrupt install
            return {}

    keywords = read("keywords.json")
    emoji = read("emoji.json")
    power = {
        lang: frozenset(str(w).lower() for w in entry.get("power", ()))
        for lang, entry in keywords.items()
        if isinstance(entry, dict) and lang != "$comment"
    }
    fillers = {
        lang: frozenset(str(w).lower() for w in entry.get("fillers", ()))
        for lang, entry in keywords.items()
        if isinstance(entry, dict) and lang != "$comment"
    }
    emoji_map = {
        lang: {str(k).lower(): str(v) for k, v in entry.items()}
        for lang, entry in emoji.items()
        if isinstance(entry, dict) and lang not in ("$comment", "version", "maxPerCue")
    }
    max_emoji = emoji.get("maxPerCue", MAX_EMOJI_PER_CUE)
    return Lexicon(power, fillers, emoji_map, int(max_emoji) if isinstance(max_emoji, int) else MAX_EMOJI_PER_CUE)


# ---------------------------------------------------------------------------
# Text helpers (kept simple so the TypeScript port stays identical)
# ---------------------------------------------------------------------------


def _is_punct_char(ch: str) -> bool:
    return unicodedata.category(ch)[0] in ("P", "Z")


def strip_punctuation(text: str) -> str:
    start = 0
    end = len(text)
    while start < end and _is_punct_char(text[start]):
        start += 1
    while end > start and _is_punct_char(text[end - 1]):
        end -= 1
    return text[start:end]


def is_punctuation_only(text: str) -> bool:
    return bool(text) and all(_is_punct_char(ch) for ch in text)


def is_sentence_end(text: str) -> bool:
    return bool(text) and text[-1] in SENTENCE_END


def is_clause_end(text: str) -> bool:
    return bool(text) and text[-1] in CLAUSE_END


def _has_digit(text: str) -> bool:
    return any(unicodedata.category(ch) == "Nd" for ch in text)


def _is_all_caps(text: str) -> bool:
    letters = [ch for ch in text if unicodedata.category(ch)[0] == "L"]
    return len(letters) >= 3 and all(unicodedata.category(ch) == "Lu" for ch in letters)


def lookup_keys(text: str) -> list[str]:
    """Candidate dictionary keys for a word (lowercase, punctuation stripped)."""
    base = strip_punctuation(text).lower()
    if not base:
        return []
    keys = [base]
    for suffix in _ENGLISH_SUFFIXES:
        if base.endswith(suffix) and len(base) - len(suffix) >= 3:
            keys.append(base[: -len(suffix)])
    return keys


def is_emphasized(text: str, language: str | None, lexicon: Lexicon) -> bool:
    stripped = strip_punctuation(text)
    if not stripped:
        return False
    if _has_digit(text):
        return True
    if any(ch in CURRENCY for ch in text) or any(ch in PERCENT for ch in text):
        return True
    if _is_all_caps(stripped):
        return True
    words = lexicon.power.get(base_language(language))
    if words:
        return any(key in words for key in lookup_keys(stripped))
    return False


def lookup_emoji(text: str, language: str | None, lexicon: Lexicon) -> str | None:
    table = lexicon.emoji.get(base_language(language))
    if not table:
        return None
    for key in lookup_keys(text):
        if key in table:
            return table[key]
    return None


def is_filler(text: str, language: str | None, lexicon: Lexicon) -> bool:
    words = lexicon.fillers.get(base_language(language))
    if not words:
        return False
    return strip_punctuation(text).lower() in words


# ---------------------------------------------------------------------------
# Word list
# ---------------------------------------------------------------------------


def normalize_words(words: Iterable[dict[str, Any]], duration: float | None = None) -> list[dict[str, Any]]:
    """Clean a raw word list: merge punctuation, repair timings, drop empties."""
    merged: list[dict[str, Any]] = []
    for word in words:
        text = str(word.get("text", "")).strip()
        if not text:
            continue
        start = float(word.get("start", 0.0) or 0.0)
        end = float(word.get("end", start) or start)
        if is_punctuation_only(text) and merged:
            merged[-1]["text"] += text
            merged[-1]["end"] = max(merged[-1]["end"], end)
            continue
        merged.append({"text": text, "start": start, "end": end})

    limit = float(duration) if duration and duration > 0 else None
    result: list[dict[str, Any]] = []
    cursor = 0.0
    for word in merged:
        start = max(0.0, word["start"])
        end = max(word["end"], start + MIN_WORD_DURATION)
        if start < cursor:
            start = cursor
            end = max(end, start + MIN_WORD_DURATION)
        if limit is not None:
            start = min(start, limit)
            end = min(end, limit)
            if end <= start:
                end = start + MIN_WORD_DURATION
        word["start"] = start
        word["end"] = end
        cursor = end
        result.append(word)
    return result


def flatten_words(transcript: dict[str, Any]) -> list[dict[str, Any]]:
    """Flatten ``transcript['segments'][*]['words']`` into a word list."""
    words: list[dict[str, Any]] = []
    for segment in transcript.get("segments", []) or []:
        seg_start = float(segment.get("start", 0.0) or 0.0)
        seg_end = float(segment.get("end", seg_start) or seg_start)
        seg_words = segment.get("words") or []
        if seg_words:
            for word in seg_words:
                words.append(
                    {
                        "text": str(word.get("text", word.get("word", ""))).strip(),
                        "start": float(word.get("start", seg_start) or seg_start),
                        "end": float(word.get("end", seg_end) or seg_end),
                    }
                )
            continue
        text = str(segment.get("text", "")).strip()
        if not text:
            continue
        parts = text.split()
        span = max(0.0, seg_end - seg_start) / len(parts)
        for index, part in enumerate(parts):
            words.append(
                {
                    "text": part,
                    "start": seg_start + index * span,
                    "end": seg_start + (index + 1) * span,
                }
            )
    return normalize_words(words, transcript.get("duration"))


# ---------------------------------------------------------------------------
# Grouping
# ---------------------------------------------------------------------------


def _char_len(words: list[dict[str, Any]]) -> int:
    return sum(len(word["text"]) for word in words) + max(0, len(words) - 1)


def _words_to_sentence_end(words: list[dict[str, Any]], start: int, limit: int) -> int:
    """Number of words from *start* up to the next sentence end (capped)."""
    count = 0
    index = start
    while index < len(words) and count < limit:
        count += 1
        if is_sentence_end(words[index]["text"]):
            return count
        index += 1
    return limit


def group_words(words: list[dict[str, Any]], grouping: Grouping) -> list[list[dict[str, Any]]]:
    """Group words into cues.  Returns a list of word lists."""
    max_words = max(1, grouping.max_words)
    max_chars = max(4, grouping.max_chars) * max(1, grouping.max_lines)
    cues: list[list[dict[str, Any]]] = []
    current: list[dict[str, Any]] = []
    carry: list[dict[str, Any]] = []

    def flush() -> None:
        nonlocal current
        if current:
            cues.append(current)
            current = []

    for index, word in enumerate(words):
        if current:
            previous = current[-1]
            gap = word["start"] - previous["end"]
            projected = _char_len(current) + 1 + len(word["text"])
            duration = word["end"] - current[0]["start"]

            reason: str | None = None
            if len(current) >= max_words:
                reason = "words"
            elif projected > max_chars:
                reason = "chars"
            elif duration > grouping.max_duration:
                reason = "duration"
            elif is_sentence_end(previous["text"]):
                reason = "sentence"
            elif (
                grouping.mode != "sentence"
                and grouping.break_on_punctuation
                and is_clause_end(previous["text"])
                and len(current) >= grouping.min_words
            ):
                reason = "clause"
            elif gap >= grouping.break_on_pause:
                reason = "pause"

            if reason:
                if grouping.balance and max_words > 1 and reason in ("words", "chars", "duration"):
                    remaining = _words_to_sentence_end(words, index, max_words)
                    if remaining < max_words and remaining * 2 <= max_words:
                        keep = -(-(len(current) + remaining) // 2)  # ceil
                        if keep < len(current):
                            carry = current[keep:]
                            current = current[:keep]
                flush()
                # The carried words come before the current word, so the next
                # cue starts with them.
                if carry:
                    current = carry
                    carry = []

        current.append(word)

    flush()
    return cues


def split_lines(words: list[dict[str, Any]], grouping: Grouping) -> list[list[dict[str, Any]]]:
    """Wrap one cue into at most two balanced lines."""
    if grouping.max_lines < 2 or len(words) < 2:
        return [words]
    if _char_len(words) <= grouping.max_chars:
        return [words]

    best_score: int | None = None
    best_split = 1
    for split in range(1, len(words)):
        left = _char_len(words[:split])
        right = _char_len(words[split:])
        score = abs(left - right)
        if is_clause_end(words[split - 1]["text"]):
            score -= 4  # prefer breaking after punctuation
        if best_score is None or score < best_score:
            best_score = score
            best_split = split
    return [words[:best_split], words[best_split:]]


def decorate_words(
    words: list[dict[str, Any]],
    *,
    language: str | None,
    lexicon: Lexicon,
    emphasis: bool,
    emoji: bool,
) -> None:
    """Tag emphasis words and attach at most one emoji per cue (in place)."""
    for word in words:
        word["emphasis"] = bool(emphasis) and is_emphasized(word["text"], language, lexicon)
        word["emoji"] = None
    if not emoji:
        return
    added = 0
    for word in words:
        if added >= lexicon.max_emoji_per_cue:
            break
        found = lookup_emoji(word["text"], language, lexicon)
        if found:
            word["emoji"] = found
            added += 1


def build_cues(
    transcript: dict[str, Any],
    grouping: Grouping,
    *,
    language: str | None = None,
    emphasis: bool = True,
    emoji: bool = False,
    hide_fillers: bool = False,
    lexicon: Lexicon | None = None,
) -> dict[str, Any]:
    """Build the cue document used by the renderer, the exporters and the app."""
    lexicon = lexicon if lexicon is not None else load_lexicon()
    language = language or transcript.get("language") or "en"
    words = flatten_words(transcript)
    if hide_fillers:
        words = [word for word in words if not is_filler(word["text"], language, lexicon)]

    cues: list[dict[str, Any]] = []
    for cue_words in group_words(words, grouping):
        lines = split_lines(cue_words, grouping)
        decorate_words(cue_words, language=language, lexicon=lexicon, emphasis=emphasis, emoji=emoji)
        for position, word in enumerate(cue_words):
            word["i"] = position
        cues.append(
            {
                "start": cue_words[0]["start"],
                "end": cue_words[-1]["end"],
                "lines": lines,
            }
        )

    return {"version": 1, "language": base_language(language), "cues": cues}


def cues_to_text(cues: dict[str, Any], *, spaced: bool = True, uppercase: bool = False) -> str:
    """Plain text of a cue document (one cue per line)."""
    joiner = " " if spaced else ""
    lines_out: list[str] = []
    for cue in cues.get("cues", []):
        parts: list[str] = []
        for line in cue.get("lines", []):
            words = [str(word.get("text", "")) for word in line]
            text = joiner.join(word for word in words if word)
            if uppercase:
                text = text.upper()
            if text:
                parts.append(text)
        lines_out.append(" ".join(parts) if spaced else "".join(parts))
    return "\n".join(lines_out)
