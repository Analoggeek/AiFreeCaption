"""AI Caption Pro engine.

The offline brain of AI Caption Pro by Analoggeek:

* speech-to-text with word-level timestamps (faster-whisper / Whisper),
* smart grouping of words into caption cues,
* pixel-accurate caption layout and ASS generation (HarfBuzz + libass),
* subtitle export (SRT / VTT / TXT / JSON / ASS),
* burn-in rendering with FFmpeg.

Everything runs locally; no audio or video ever leaves the machine.

Copyright (c) 2026 Analoggeek.  Proprietary - see the LICENSE file at the
repository root.
"""

from __future__ import annotations

__version__ = "1.0.0"
PRODUCT_NAME = "AI Caption Pro"
VENDOR = "Analoggeek"

__all__ = ["PRODUCT_NAME", "VENDOR", "__version__"]
