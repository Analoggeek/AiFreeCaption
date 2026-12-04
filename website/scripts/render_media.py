#!/usr/bin/env python3
"""Render the website's pictures and its hero clip with the real engine.

Run with the repository's virtualenv active (it needs Pillow, fontTools and
imageio-ffmpeg, which the engine already depends on):

    python website/scripts/render_media.py              # everything
    python website/scripts/render_media.py previews     # only the style gallery
    python website/scripts/render_media.py hero og
    python website/scripts/render_media.py backdrops
    python website/scripts/render_media.py screens --screenshots shot-a.png shot-b.png
    python website/scripts/render_media.py models mark

What it writes (all of it is committed):

* ``website/public/previews/<preset>-<n>.webp`` - transparent frames of every
  preset in ``shared/caption-styles.json``, one per word of the preset's own
  ``previewText``, plus ``-emoji`` variants where auto-emoji changes the frame;
* ``website/src/generated/previews.json`` - the list of those frames;
* ``website/public/media/hero.mp4`` and ``hero-poster.webp`` - a slow push-in
  on a backdrop with captions burned in by the engine;
* ``website/public/og.jpg`` - the Open Graph card;
* ``website/public/fonts/*.woff2`` - Latin subsets of the shared font pack;
* ``website/public/favicon.svg`` - the mark (CC in Anton, half highlighted);
* ``website/src/generated/models.json`` - the engine's speech model catalogue;
* ``website/public/backdrops/*.jpg`` - the backdrops, cropped to 16:9;
* ``website/public/media/app-*.webp`` - app screenshots (converted from PNGs
  captured from the running desktop app).

Nothing here is drawn by hand: every caption comes out of
``aicaption_engine.cli``, the same code the desktop app runs.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
SHARED = ROOT / "shared"
WEBSITE = ROOT / "website"
PUBLIC = WEBSITE / "public"
PREVIEWS = PUBLIC / "previews"
MEDIA = PUBLIC / "media"
FONTS = PUBLIC / "fonts"
GENERATED = WEBSITE / "src" / "generated"
BACKDROPS = PUBLIC / "backdrops"

WIDTH, HEIGHT = 1280, 720

# The gallery animates a preset by flipping through one frame per word, so the
# words of a sample caption are spaced evenly: 0.40 s of speech, 0.04 s of air.
WORD_START = 0.30
WORD_LENGTH = 0.40
WORD_STEP = 0.44

# Where inside a word a frame is taken.  Most animations look best mid-word;
# a bounce is caught at the top of its first hop and typed text once the word
# has appeared.
SAMPLE_FRACTION = {
    "pop": 0.5,
    "scale": 0.5,
    "glow": 0.5,
    "none": 0.5,
    "fade": 0.5,
    "karaoke": 0.6,
    "typewriter": 0.85,
    "word": 0.85,
}

HERO_STYLE = "hormozi"
HERO_FPS = 30
HERO_DURATION = 8.0
HERO_WORDS: list[tuple[str, float, float]] = [
    ("Stop", 0.30, 0.62),
    ("wasting", 0.62, 1.05),
    ("hours", 1.05, 1.50),
    ("on", 1.50, 1.70),
    ("captions.", 1.70, 2.30),
    ("AI", 2.60, 2.95),
    ("Caption", 2.95, 3.40),
    ("Pro", 3.40, 3.80),
    ("does", 3.80, 4.05),
    ("it", 4.05, 4.20),
    ("offline.", 4.20, 4.80),
    ("Pick", 5.10, 5.40),
    ("a", 5.40, 5.55),
    ("style.", 5.55, 6.05),
    ("Export", 6.35, 6.75),
    ("in", 6.75, 6.90),
    ("one", 6.90, 7.15),
    ("click.", 7.15, 7.60),
]
HERO_POSTER_TIME = 1.30

OG_SIZE = (1200, 630)
OG_STYLE = "hormozi"
OG_TEXT = "THIS CHANGES EVERYTHING"

PAPER = (241, 237, 228)
INK = (19, 19, 18)
MARKER = (255, 229, 0)

# Latin subsets of the shared font pack (see shared/fonts/licenses).
WEB_FONTS = {
    "anton.woff2": ("anton.ttf", 400),
    "inter-medium.woff2": ("inter-medium.ttf", 500),
    "inter-extra-bold.woff2": ("inter-extra-bold.ttf", 800),
    "space-mono-bold.woff2": ("space-mono-bold.ttf", 700),
}
SUBSET_UNICODES = (
    "U+0020-007E,U+00A0-00FF,U+2013,U+2014,U+2018,U+2019,U+201C,U+201D,"
    "U+2022,U+2026,U+2192,U+2713,U+2714"
)


# --------------------------------------------------------------------------- helpers


def log(message: str) -> None:
    print(message, flush=True)


def engine(*args: str) -> dict[str, Any]:
    """Run one engine command and return the data of its result line."""
    command = [
        sys.executable,
        "-m",
        "aicaption_engine.cli",
        "--quiet",
        "--shared-dir",
        str(SHARED),
        *args,
    ]
    done = subprocess.run(command, capture_output=True, text=True, check=False, cwd=ROOT)
    for line in reversed(done.stdout.splitlines()):
        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            continue
        if "ok" in payload:
            if not payload["ok"]:
                raise SystemExit(f"engine error: {payload.get('code')}: {payload.get('message')}")
            return payload.get("data") or {}
    raise SystemExit(
        f"engine produced no result (exit {done.returncode})\n"
        f"command: {' '.join(command)}\nstderr:\n{done.stderr[-2000:]}"
    )


def transcript(words: list[tuple[str, float, float]], language: str, duration: float) -> dict[str, Any]:
    text = " ".join(word for word, _, _ in words)
    return {
        "version": 1,
        "engine": "website",
        "model": "website",
        "language": language,
        "languageProbability": 1.0,
        "duration": duration,
        "text": text,
        "segments": [
            {
                "id": 0,
                "start": words[0][1],
                "end": words[-1][2],
                "text": text,
                "words": [
                    {"text": word, "start": start, "end": end, "probability": 1.0}
                    for word, start, end in words
                ],
            }
        ],
    }


def evenly_spaced(text: str) -> list[tuple[str, float, float]]:
    words = text.split()
    return [
        (word, WORD_START + index * WORD_STEP, WORD_START + index * WORD_STEP + WORD_LENGTH)
        for index, word in enumerate(words)
    ]


def language_of(text: str) -> str:
    return "hi" if any("\u0900" <= char <= "\u097f" for char in text) else "en"


def to_webp(source: Path, target: Path, *, lossless: bool = True, quality: int = 86) -> None:
    from PIL import Image

    target.parent.mkdir(parents=True, exist_ok=True)
    image = Image.open(source)
    image.load()
    if lossless:
        image.save(target, "WEBP", lossless=True, method=6, exact=True)
    else:
        image.convert("RGB").save(target, "WEBP", quality=quality, method=6)


def ffmpeg_exe() -> str:
    import imageio_ffmpeg

    return imageio_ffmpeg.get_ffmpeg_exe()


def run_ffmpeg(*args: str) -> None:
    done = subprocess.run([ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-y", *args], check=False)
    if done.returncode != 0:
        raise SystemExit(f"ffmpeg failed with exit {done.returncode}: {' '.join(args)}")


def styles() -> list[dict[str, Any]]:
    data = json.loads((SHARED / "caption-styles.json").read_text(encoding="utf-8"))
    return data["styles"]


# --------------------------------------------------------------------------- previews


def sample_time(preset: dict[str, Any], start: float, end: float) -> float:
    style = preset.get("style", {})
    animation = style.get("animation", "pop")
    if animation == "bounce":
        duration = float(style.get("animationParams", {}).get("duration", 120)) / 1000.0
        return start + min(duration, (end - start) * 0.6)
    fraction = SAMPLE_FRACTION.get(animation, 0.5)
    return start + (end - start) * fraction


def render_previews() -> None:
    """One transparent frame per word of every preset's preview text."""
    PREVIEWS.mkdir(parents=True, exist_ok=True)
    GENERATED.mkdir(parents=True, exist_ok=True)
    for old in PREVIEWS.glob("*.webp"):
        old.unlink()

    manifest: dict[str, Any] = {"width": WIDTH, "height": HEIGHT, "step": WORD_STEP, "presets": []}
    work = Path(tempfile.mkdtemp(prefix="aicaption-site-"))
    try:
        for preset in styles():
            preset_id = preset["id"]
            words = evenly_spaced(preset["previewText"])
            duration = words[-1][2] + 0.5
            path = work / f"{preset_id}.json"
            path.write_text(
                json.dumps(transcript(words, language_of(preset["previewText"]), duration), ensure_ascii=False),
                encoding="utf-8",
            )

            frames: list[str] = []
            emoji_frames: list[str | None] = []
            for index, (_, start, end) in enumerate(words):
                at = f"{sample_time(preset, start, end):.3f}"
                plain = work / f"{preset_id}-{index}.png"
                with_emoji = work / f"{preset_id}-{index}-emoji.png"
                common = [
                    "still",
                    "--transcript",
                    str(path),
                    "--style",
                    preset_id,
                    "--time",
                    at,
                    "--width",
                    str(WIDTH),
                    "--height",
                    str(HEIGHT),
                    "--transparent",
                ]
                engine(*common, "--out", str(plain))
                engine(*common, "--emoji", "--out", str(with_emoji))

                name = f"{preset_id}-{index}.webp"
                to_webp(plain, PREVIEWS / name)
                frames.append(name)
                if with_emoji.read_bytes() == plain.read_bytes():
                    emoji_frames.append(None)
                else:
                    emoji_name = f"{preset_id}-{index}-emoji.webp"
                    to_webp(with_emoji, PREVIEWS / emoji_name)
                    emoji_frames.append(emoji_name)
            emoji_count = sum(1 for item in emoji_frames if item)
            log(f"  {preset_id:<16} {len(frames)} frames, {emoji_count} with emoji")
            manifest["presets"].append({"id": preset_id, "frames": frames, "emojiFrames": emoji_frames})
    finally:
        shutil.rmtree(work, ignore_errors=True)

    (GENERATED / "previews.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    log(f"wrote {len(manifest['presets'])} presets to {PREVIEWS.relative_to(ROOT)}")


# --------------------------------------------------------------------------- backdrops


def fit_backdrops() -> None:
    """Centre-crop the backdrops to 16:9 so they line up with the caption frames."""
    from PIL import Image

    for source in sorted(BACKDROPS.glob("*.jpg")):
        image = Image.open(source).convert("RGB")
        height = min(image.height, round(image.width * HEIGHT / WIDTH))
        width = round(height * WIDTH / HEIGHT)
        left = (image.width - width) // 2
        top = (image.height - height) // 2
        image = image.crop((left, top, left + width, top + height)).resize((WIDTH, HEIGHT), Image.LANCZOS)
        image.save(source, quality=88, optimize=True)
        log(f"  {source.name} {WIDTH}x{HEIGHT} {source.stat().st_size / 1024:.0f} kB")


# --------------------------------------------------------------------------- hero clip


def render_hero() -> None:
    """A slow push-in on the creator backdrop, captioned by the engine."""
    MEDIA.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="aicaption-hero-"))
    try:
        frames = round(HERO_DURATION * HERO_FPS)
        source = work / "push-in.mp4"
        # Upscale first: zoompan moves its window in whole source pixels, and a
        # 4K source keeps that step below a third of an output pixel.
        run_ffmpeg(
            "-loop",
            "1",
            "-i",
            str(BACKDROPS / "creator.jpg"),
            "-vf",
            (
                "scale=3840:-2,"
                f"zoompan=z='min(zoom+0.0005,1.25)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
                f":d={frames}:s={WIDTH}x{HEIGHT}:fps={HERO_FPS},format=yuv420p"
            ),
            "-frames:v",
            str(frames),
            "-c:v",
            "libx264",
            "-crf",
            "12",
            "-preset",
            "medium",
            str(source),
        )

        path = work / "hero.json"
        path.write_text(json.dumps(transcript(HERO_WORDS, "en", HERO_DURATION)), encoding="utf-8")
        rendered = work / "hero.mp4"
        engine(
            "render",
            "--input",
            str(source),
            "--transcript",
            str(path),
            "--out",
            str(rendered),
            "--style",
            HERO_STYLE,
            "--emoji",
            "--codec",
            "h264",
            "--crf",
            "25",
            "--preset",
            "slow",
            "--audio",
            "none",
            "--work-dir",
            str(work / "render"),
        )
        # Put the index at the front so the clip starts playing while it loads.
        run_ffmpeg("-i", str(rendered), "-c", "copy", "-movflags", "+faststart", str(MEDIA / "hero.mp4"))

        poster = work / "poster.png"
        engine(
            "still",
            "--input",
            str(source),
            "--transcript",
            str(path),
            "--style",
            HERO_STYLE,
            "--emoji",
            "--time",
            f"{HERO_POSTER_TIME:.2f}",
            "--out",
            str(poster),
        )
        to_webp(poster, MEDIA / "hero-poster.webp", lossless=False, quality=84)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    size = (MEDIA / "hero.mp4").stat().st_size
    log(f"wrote hero.mp4 ({size / 1024:.0f} kB) and hero-poster.webp")


# --------------------------------------------------------------------------- Open Graph card


def draw_mark(size: int) -> "Image.Image":
    """The app mark: CC in Anton on ink, with the lower half of the letters highlighted."""
    from PIL import Image, ImageDraw, ImageFont

    font = ImageFont.truetype(str(SHARED / "fonts" / "anton.ttf"), round(size * 0.76))
    centre = (size / 2, size / 2 - size * 0.01)
    bar = (round(size * 0.11), round(size * 0.484), round(size * 0.89), round(size * 0.828))

    plain = Image.new("RGB", (size, size), INK)
    ImageDraw.Draw(plain).text(centre, "CC", font=font, fill=PAPER, anchor="mm")
    marked = Image.new("RGB", (size, size), MARKER)
    ImageDraw.Draw(marked).text(centre, "CC", font=font, fill=INK, anchor="mm")

    mark = Image.new("RGB", (size, size), INK)
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, size - 1, size - 1), radius=round(size * 0.2), fill=255)
    mark.paste(plain, (0, 0), mask)
    mark.paste(marked.crop(bar), (bar[0], bar[1]))
    return mark


def render_og() -> None:
    from PIL import Image, ImageDraw, ImageFont

    words = evenly_spaced(OG_TEXT)
    work = Path(tempfile.mkdtemp(prefix="aicaption-og-"))
    try:
        path = work / "og.json"
        path.write_text(json.dumps(transcript(words, "en", words[-1][2] + 0.5)), encoding="utf-8")
        still = work / "og.png"
        engine(
            "still",
            "--transcript",
            str(path),
            "--style",
            OG_STYLE,
            "--time",
            f"{words[1][1] + WORD_LENGTH * 0.5:.3f}",
            "--width",
            str(WIDTH),
            "--height",
            str(HEIGHT),
            "--transparent",
            "--out",
            str(still),
        )

        width, height = OG_SIZE
        card = Image.new("RGB", OG_SIZE, PAPER)
        draw = ImageDraw.Draw(card)
        display = ImageFont.truetype(str(SHARED / "fonts" / "anton.ttf"), 124)
        name = ImageFont.truetype(str(SHARED / "fonts" / "anton.ttf"), 34)
        label = ImageFont.truetype(str(SHARED / "fonts" / "inter-extra-bold.ttf"), 24)
        small = ImageFont.truetype(str(SHARED / "fonts" / "inter-medium.ttf"), 20)

        mark = draw_mark(60)
        card.paste(mark, (60, 48))
        draw.text((136, 48), "AI CAPTION PRO", font=name, fill=INK)

        draw.text((56, 142), "EVERY WORD,", font=display, fill=INK)
        left, top, right, bottom = draw.textbbox((56, 276), "ON CUE.", font=display)
        draw.rectangle((left - 12, top + 26, right + 14, bottom + 8), fill=MARKER)
        draw.text((56, 276), "ON CUE.", font=display, fill=INK)

        # A frame from the hero backdrop with the engine's captions on it.
        frame_width, frame_height = 474, 267
        frame_x, frame_y = 668, 302
        draw.rectangle((frame_x + 14, frame_y + 14, frame_x + frame_width + 14, frame_y + frame_height + 14), fill=MARKER)
        backdrop = Image.open(BACKDROPS / "creator.jpg").convert("RGB").resize((frame_width, frame_height), Image.LANCZOS)
        card.paste(backdrop, (frame_x, frame_y))
        caption = Image.open(still).convert("RGBA").resize((frame_width, frame_height), Image.LANCZOS)
        card.paste(caption, (frame_x, frame_y), caption)
        draw.rectangle(
            (frame_x - 3, frame_y - 3, frame_x + frame_width + 2, frame_y + frame_height + 2),
            outline=INK,
            width=3,
        )

        draw.text((60, 548), "FREE  /  OFFLINE  /  NO WATERMARK", font=label, fill=INK)
        draw.text((60, 584), "13 styles, 33 fonts, 99 languages. Windows, macOS, Linux.", font=small, fill=(69, 67, 62))

        card.save(PUBLIC / "og.jpg", quality=90, optimize=True)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    log("wrote og.jpg")


# --------------------------------------------------------------------------- the mark


def render_mark() -> None:
    """The favicon: the same mark as a vector, with CC taken from Anton's outlines."""
    from fontTools.pens.svgPathPen import SVGPathPen
    from fontTools.pens.transformPen import TransformPen
    from fontTools.ttLib import TTFont

    font = TTFont(SHARED / "fonts" / "anton.ttf")
    glyphs = font.getGlyphSet()
    cmap = font.getBestCmap()
    advances = font["hmtx"]

    size, cap_height, tracking = 64, 42, 1.5
    scale = cap_height / font["OS/2"].sCapHeight
    letters = "CC"
    total = sum(advances[cmap[ord(letter)]][0] * scale for letter in letters) + tracking * (len(letters) - 1)
    x = (size - total) / 2
    base = (size + cap_height) / 2

    paths = []
    for letter in letters:
        pen = SVGPathPen(glyphs, ntos=lambda value: f"{value:.1f}".rstrip("0").rstrip("."))
        glyphs[cmap[ord(letter)]].draw(TransformPen(pen, (scale, 0, 0, -scale, x, base)))
        paths.append(pen.getCommands())
        x += advances[cmap[ord(letter)]][0] * scale + tracking
    outline = " ".join(paths)

    # The bar covers the lower part of the letters; inside it they are ink on yellow.
    bar = '<rect x="7" y="31" width="50" height="22" rx="2"/>'
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" role="img" aria-label="AI Caption Pro">
  <defs><clipPath id="bar">{bar}</clipPath></defs>
  <rect width="64" height="64" rx="13" fill="#131312"/>
  {bar.replace("/>", ' fill="#ffe500"/>')}
  <path d="{outline}" fill="#f1ede4"/>
  <path d="{outline}" fill="#131312" clip-path="url(#bar)"/>
</svg>
"""
    (PUBLIC / "favicon.svg").write_text(svg, encoding="utf-8")
    log("wrote favicon.svg")


# --------------------------------------------------------------------------- speech models


def render_models() -> None:
    """The engine's catalogue of speech models, for the size chart on the page."""
    GENERATED.mkdir(parents=True, exist_ok=True)
    data = engine("models")
    models = [
        {
            "id": model["id"],
            "downloadMb": model["downloadMb"],
            "englishOnly": model["englishOnly"],
            "recommended": model["recommended"],
        }
        for model in data["models"]
    ]
    (GENERATED / "models.json").write_text(json.dumps({"models": models}, indent=2) + "\n", encoding="utf-8")
    log(f"wrote {len(models)} models to src/generated/models.json")


# --------------------------------------------------------------------------- fonts


def subset_fonts() -> None:
    from fontTools import subset
    from fontTools.ttLib import TTFont

    FONTS.mkdir(parents=True, exist_ok=True)
    for old in FONTS.glob("*.woff2"):
        old.unlink()
    for target, (source, _) in WEB_FONTS.items():
        font = TTFont(SHARED / "fonts" / source)
        options = subset.Options()
        options.flavor = "woff2"
        options.layout_features = ["kern", "liga", "calt"]
        options.name_IDs = [1, 2, 4, 6]
        options.notdef_outline = True
        subsetter = subset.Subsetter(options)
        subsetter.populate(unicodes=subset.parse_unicodes(SUBSET_UNICODES))
        subsetter.subset(font)
        font.flavor = "woff2"
        font.save(FONTS / target)
        log(f"  {target:<30} {(FONTS / target).stat().st_size / 1024:.0f} kB")
    log(f"wrote {len(WEB_FONTS)} web fonts to {FONTS.relative_to(ROOT)}")


# --------------------------------------------------------------------------- screenshots


def convert_screens(paths: list[str]) -> None:
    """Turn PNG screenshots of the app into WebP (the status bar is cropped)."""
    from PIL import Image

    MEDIA.mkdir(parents=True, exist_ok=True)
    for item in paths:
        source = Path(item)
        image = Image.open(source).convert("RGB")
        # The browser preview shows a "dev server" label in the status bar.
        image = image.crop((0, 0, image.width, image.height - 34))
        target = MEDIA / f"app-{source.stem}.webp"
        image.save(target, "WEBP", quality=88, method=6)
        log(f"  {target.name} {image.width}x{image.height} {target.stat().st_size / 1024:.0f} kB")


# --------------------------------------------------------------------------- entry point


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument(
        "steps",
        nargs="*",
        default=["backdrops", "fonts", "mark", "models", "previews", "hero", "og"],
        metavar="STEP",
        help="what to render: backdrops, fonts, mark, models, previews, hero, og, screens"
        " (default: backdrops fonts mark models previews hero og)",
    )
    parser.add_argument(
        "--screenshots",
        nargs="+",
        default=[],
        metavar="PNG",
        help="PNG files for the 'screens' step",
    )
    args = parser.parse_args()

    known = {"backdrops", "fonts", "mark", "models", "previews", "hero", "og", "screens"}
    unknown = [step for step in args.steps if step not in known]
    if unknown:
        parser.error(f"unknown step(s): {', '.join(unknown)} (choose from {', '.join(sorted(known))})")

    for step in args.steps:
        log(f"[{step}]")
        if step == "backdrops":
            fit_backdrops()
        elif step == "fonts":
            subset_fonts()
        elif step == "mark":
            render_mark()
        elif step == "models":
            render_models()
        elif step == "previews":
            render_previews()
        elif step == "hero":
            render_hero()
        elif step == "og":
            render_og()
        elif step == "screens":
            if not args.screenshots:
                raise SystemExit("the 'screens' step needs at least one PNG file")
            convert_screens(args.screenshots)


if __name__ == "__main__":
    main()
