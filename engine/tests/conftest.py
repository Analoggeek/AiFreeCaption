"""Shared fixtures.

The tests run against the repository checkout (``engine/`` next to
``shared/``), so they work without installing the package.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
ENGINE = ROOT / "engine"
if str(ENGINE) not in sys.path:
    sys.path.insert(0, str(ENGINE))

from aicaption_engine.fonts import load_fontbook  # noqa: E402
from aicaption_engine.layout import layout_cues  # noqa: E402
from aicaption_engine.segments import build_cues, load_lexicon  # noqa: E402
from aicaption_engine.styles import load_style_library  # noqa: E402

WORDS: list[tuple[str, float, float]] = [
    ("We", 0.00, 0.22), ("are", 0.22, 0.40), ("going", 0.40, 0.62), ("to", 0.62, 0.72),
    ("make", 0.72, 0.92), ("a", 0.92, 1.02), ("million", 1.02, 1.40), ("dollars", 1.40, 1.85),
    ("today,", 1.85, 2.25), ("and", 2.60, 2.80), ("it", 2.80, 2.95), ("works.", 2.95, 3.60),
    ("This", 3.90, 4.10), ("changes", 4.10, 4.50), ("everything", 4.50, 5.10), ("right", 5.10, 5.40),
    ("now", 5.40, 5.80),
]

GROUPING_KEYS = frozenset(
    {
        "mode", "maxWords", "maxChars", "maxLines", "maxDuration",
        "minWords", "breakOnPunctuation", "breakOnPause", "balance",
    }
)


@pytest.fixture(scope="session")
def shared_dir() -> Path:
    directory = ROOT / "shared"
    if not (directory / "caption-styles.json").is_file():
        pytest.skip("shared/ resources are not available")
    return directory


@pytest.fixture(scope="session")
def fontbook(shared_dir: Path):
    return load_fontbook(shared_dir / "fonts")


@pytest.fixture(scope="session")
def library(shared_dir: Path):
    return load_style_library(shared_dir)


@pytest.fixture(scope="session")
def lexicon(shared_dir: Path):
    return load_lexicon(str(shared_dir))


@pytest.fixture
def transcript() -> dict[str, Any]:
    return {
        "version": 1,
        "language": "en",
        "duration": 6.0,
        "segments": [
            {
                "id": 0,
                "start": 0.0,
                "end": 6.0,
                "text": " ".join(word for word, _, _ in WORDS),
                "words": [{"text": word, "start": start, "end": end} for word, start, end in WORDS],
            }
        ],
    }


@pytest.fixture
def make_cues(library, lexicon):
    """Build the cue document for a preset with optional style/grouping overrides."""

    def build(
        transcript: dict[str, Any],
        preset: str | None = None,
        *,
        style: dict[str, Any] | None = None,
        grouping: dict[str, Any] | None = None,
        language: str | None = None,
    ) -> dict[str, Any]:
        resolved = library.resolve_style(preset, style)
        return build_cues(
            transcript,
            library.resolve_grouping(preset, grouping),
            language=language or transcript.get("language") or "en",
            emphasis=resolved.emphasis,
            emoji=resolved.emoji,
            lexicon=lexicon,
        )

    return build


@pytest.fixture
def make_layout(make_cues, library, fontbook):
    """Lay a transcript out for a frame size; grouping keys may be mixed in."""

    def build(
        transcript: dict[str, Any],
        preset: str | None = None,
        *,
        style: dict[str, Any] | None = None,
        grouping: dict[str, Any] | None = None,
        width: int = 1920,
        height: int = 1080,
        language: str | None = None,
    ):
        style_over = dict(style or {})
        group_over = dict(grouping or {})
        for key in list(style_over):
            if key in GROUPING_KEYS:
                group_over.setdefault(key, style_over.pop(key))
        resolved = library.resolve_style(preset, style_over)
        cues = make_cues(transcript, preset, style=style_over, grouping=group_over, language=language)
        return layout_cues(
            cues,
            resolved,
            fontbook,
            width,
            height,
            language=cues["language"],
            duration=transcript.get("duration"),
        )

    return build


@pytest.fixture(scope="session")
def ffmpeg() -> str:
    from aicaption_engine.errors import FFmpegNotFoundError
    from aicaption_engine.ffmpeg import find_ffmpeg

    try:
        return find_ffmpeg()
    except FFmpegNotFoundError:
        pytest.skip("FFmpeg is not available")


@pytest.fixture(scope="session")
def sample_video(ffmpeg, tmp_path_factory) -> Path:
    """Two seconds of test pattern with a sine tone (320x180, 25 fps)."""
    from aicaption_engine.ffmpeg import run_ffmpeg

    path = tmp_path_factory.mktemp("media") / "clip.mp4"
    run_ffmpeg(
        ffmpeg,
        [
            "-f", "lavfi", "-i", "testsrc=size=320x180:rate=25",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
            "-t", "2",
            "-c:v", "libx264", "-pix_fmt", "yuv420p",
            "-c:a", "aac",
            "-shortest",
            str(path),
        ],
    )
    return path


@pytest.fixture(scope="session")
def sample_audio(ffmpeg, tmp_path_factory) -> Path:
    from aicaption_engine.ffmpeg import run_ffmpeg

    path = tmp_path_factory.mktemp("media") / "tone.m4a"
    run_ffmpeg(
        ffmpeg,
        ["-f", "lavfi", "-i", "sine=frequency=440:duration=1", "-c:a", "aac", str(path)],
    )
    return path
