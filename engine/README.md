# AI Caption Pro - engine

The offline brain of AI Caption Pro by Analoggeek. It runs entirely on the
user's machine: no audio or video ever leaves it.

* **Speech-to-text** - faster-whisper with word-level timestamps.
* **Smart grouping** - words are grouped into caption cues by word count,
  length, duration, punctuation and pauses.
* **Pixel-accurate layout** - every word is measured with HarfBuzz and placed
  explicitly, so a single word can pop, bounce or fill without disturbing its
  neighbours.
* **Burn-in** - ASS generation for libass plus FFmpeg encoding; colour emoji
  are composited as sprites because libass cannot draw colour bitmaps.
* **Export** - SRT, WebVTT, plain text, JSON and ASS.

## Install

```bash
python -m venv .venv
. .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
```

FFmpeg with libass is required. The engine looks for one in this order:
`--ffmpeg`, `AICAPTION_FFMPEG`, next to the engine, on `PATH`, and finally the
static build bundled with `imageio-ffmpeg` (installed with faster-whisper).

The bundled font pack and the caption presets live in `../shared`.

## Command line

Every command writes one JSON object per line to stdout (`--human` switches to
plain-text progress on stderr):

```json
{"type": "progress", "stage": "render", "progress": 0.42}
{"type": "result", "ok": true, "data": {"output": "out.mp4"}}
{"type": "error", "ok": false, "code": "RENDER_FAILED", "message": "..."}
```

```bash
aicaption-engine info                                   # engine, FFmpeg, fonts, models
aicaption-engine styles                                 # caption presets
aicaption-engine models                                 # speech models
aicaption-engine download-model base                    # fetch a speech model
aicaption-engine transcribe video.mp4 --model base --out transcript.json
aicaption-engine cues       --transcript transcript.json --style hormozi
aicaption-engine layout     --transcript transcript.json --style hormozi --width 1920 --height 1080
aicaption-engine export     --transcript transcript.json --style hormozi --format srt --out captions.srt
aicaption-engine render     --input video.mp4 --transcript transcript.json --style hormozi --out out.mp4
aicaption-engine still      --transcript transcript.json --style hormozi --time 1.5 --out frame.png
```

Exit codes: `0` success, `1` engine error, `2` unexpected error, `130` cancelled
(SIGINT/SIGTERM).

## Library

```python
from aicaption_engine.segments import build_cues
from aicaption_engine.styles import load_style_library
from aicaption_engine.transcribe import TranscribeOptions, transcribe

library = load_style_library()
style = library.resolve_style("hormozi", {"emoji": True})
grouping = library.resolve_grouping("hormozi")

transcript = transcribe("video.mp4", TranscribeOptions(model="base"))
cues = build_cues(transcript, grouping, emphasis=style.emphasis, emoji=style.emoji)
```

## Tests

```bash
pytest
```

The suite covers grouping, layout, motion, ASS generation, exporters, the
emoji overlay and the command-line protocol. Tests that need FFmpeg or the
bundled fonts skip themselves when those are unavailable.
