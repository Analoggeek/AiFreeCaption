#!/usr/bin/env python3
"""Render a contact sheet of the caption presets (visual QA).

Every preset is laid out with the demo transcript below and rendered at a few
timestamps, so the result shows the grouping, the colours, the animation and
the emoji of each style on one image.

    python tools/render_preset_sheet.py                      # all presets
    python tools/render_preset_sheet.py --styles neon,boxed --times 0.5,1.15
    python tools/render_preset_sheet.py --full --out ./sheet

Needs the engine (``pip install -e engine``) and an FFmpeg binary; set
``AICAPTION_FFMPEG`` if it is not on ``PATH``.
"""

from __future__ import annotations

import argparse
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ENGINE = ROOT / "engine"
if str(ENGINE) not in sys.path:
    sys.path.insert(0, str(ENGINE))

from aicaption_engine.ass import build_ass  # noqa: E402
from aicaption_engine.fonts import load_fontbook  # noqa: E402
from aicaption_engine.layout import layout_cues  # noqa: E402
from aicaption_engine.render import render_still_sequence  # noqa: E402
from aicaption_engine.segments import build_cues, load_lexicon  # noqa: E402
from aicaption_engine.styles import load_style_library  # noqa: E402

WORDS: list[tuple[str, float, float]] = [
    ("We", 0.00, 0.22), ("are", 0.22, 0.40), ("going", 0.40, 0.62), ("to", 0.62, 0.72),
    ("make", 0.72, 0.92), ("a", 0.92, 1.02), ("million", 1.02, 1.40), ("dollars", 1.40, 1.85),
    ("today,", 1.85, 2.25), ("and", 2.60, 2.80), ("it", 2.80, 2.95), ("works.", 2.95, 3.60),
    ("This", 3.90, 4.10), ("changes", 4.10, 4.50), ("everything", 4.50, 5.10),
    ("right", 5.10, 5.40), ("now", 5.40, 5.80),
]

HINDI_WORDS: list[tuple[str, float, float]] = [
    ("आज", 0.00, 0.30), ("हम", 0.30, 0.50), ("एक", 0.50, 0.70), ("मिलियन", 0.70, 1.10),
    ("डॉलर", 1.10, 1.50), ("कमाएंगे", 1.50, 2.00),
]


def transcript(words: list[tuple[str, float, float]], language: str) -> dict:
    return {
        "version": 1,
        "language": language,
        "duration": words[-1][2] + 0.2,
        "segments": [
            {
                "id": 0,
                "start": words[0][1],
                "end": words[-1][2],
                "text": " ".join(word for word, _, _ in words),
                "words": [{"text": word, "start": start, "end": end} for word, start, end in words],
            }
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, default=Path(tempfile.gettempdir()) / "aicaption-presets")
    parser.add_argument("--styles", default="all", help="comma separated preset ids, or 'all'")
    parser.add_argument("--times", default="0.5,1.15,1.6", help="comma separated timestamps in seconds")
    parser.add_argument("--size", default="1920x1080")
    parser.add_argument("--background", default="#3A3F4B")
    parser.add_argument("--full", action="store_true", help="whole frame instead of the caption band")
    parser.add_argument("--rows", type=int, default=4, help="presets per sheet")
    parser.add_argument("--cell-width", type=int, default=640)
    args = parser.parse_args()

    from PIL import Image, ImageDraw, ImageFont

    width, height = (int(value) for value in args.size.lower().split("x"))
    times = [float(value) for value in args.times.split(",") if value.strip()]
    shared = ROOT / "shared"
    fonts_dir = shared / "fonts"
    emoji_font = fonts_dir / "noto-color-emoji.ttf"
    library = load_style_library(shared)
    fontbook = load_fontbook(fonts_dir)
    lexicon = load_lexicon(str(shared))
    ids = library.ids() if args.styles == "all" else [item.strip() for item in args.styles.split(",") if item.strip()]
    args.out.mkdir(parents=True, exist_ok=True)

    cells: dict[str, list[Path]] = {}
    for preset in ids:
        language = "hi" if preset.startswith("devanagari") else "en"
        words = HINDI_WORDS if language == "hi" else WORDS
        style = library.resolve_style(preset, None)
        cues = build_cues(
            transcript(words, language),
            library.resolve_grouping(preset, None),
            language=language,
            emphasis=style.emphasis,
            emoji=style.emoji,
            lexicon=lexicon,
        )
        layout = layout_cues(cues, style, fontbook, width, height, language=language, duration=cues.get("duration"))
        ass = build_ass(layout, f"AI Caption Pro - {preset}")
        directory = args.out / preset
        cells[preset] = [
            Path(path)
            for path in render_still_sequence(
                ass,
                layout,
                directory,
                times=times,
                fonts_dir=fonts_dir,
                emoji_font=emoji_font if style.emoji else None,
                background=args.background,
            )
        ]
        print(f"{preset:16} {len(layout.cues)} cues -> {directory}")

    cell_width = args.cell_width
    first = Image.open(cells[ids[0]][0])
    top = 0 if args.full else round(first.height * 0.5)
    cell_height = round(cell_width * (first.height - top) / first.width)
    label = ImageFont.load_default(size=18)
    for sheet_index in range(0, len(ids), args.rows):
        chunk = ids[sheet_index : sheet_index + args.rows]
        sheet = Image.new("RGB", (cell_width * len(times), cell_height * len(chunk)), "#111318")
        draw = ImageDraw.Draw(sheet)
        for row, preset in enumerate(chunk):
            for column, path in enumerate(cells[preset]):
                frame = Image.open(path).convert("RGB").crop((0, top, first.width, first.height))
                frame = frame.resize((cell_width, cell_height), Image.LANCZOS)
                sheet.paste(frame, (column * cell_width, row * cell_height))
            draw.text((10, row * cell_height + 8), f"{preset}  @ {', '.join(f'{t:g}s' for t in times)}", fill="#FFFFFF", font=label)
        target = args.out / f"sheet_{sheet_index // args.rows}.png"
        sheet.save(target)
        print(f"sheet: {target} {sheet.size} {chunk}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
