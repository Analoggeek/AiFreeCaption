#!/usr/bin/env python3
"""Draw the app icon (desktop/build/icon.png) with Pillow.

    python desktop/scripts/make-icon.py

electron-builder turns the PNG into the Windows .ico and the macOS .icns.
"""

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[2]
SIZE = 1024

image = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
draw = ImageDraw.Draw(image)
draw.rounded_rectangle((0, 0, SIZE - 1, SIZE - 1), radius=round(SIZE * 0.22), fill=(25, 240, 255, 255))
font = ImageFont.truetype(str(ROOT / "shared" / "fonts" / "montserrat-black.ttf"), round(SIZE * 0.4))
draw.text((SIZE / 2, SIZE * 0.49), "CC", font=font, fill=(4, 22, 26, 255), anchor="mm")
target = ROOT / "desktop" / "build" / "icon.png"
image.save(target)
print(f"wrote {target.relative_to(ROOT)} ({SIZE}x{SIZE})")
