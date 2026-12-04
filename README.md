# AiFreeCaption

Free, offline AI captions for video. Everything runs on your own machine: no
account, no upload, no watermark.

This repository holds the three parts of the product:

| Folder    | What it is                                                        |
| --------- | ----------------------------------------------------------------- |
| `engine/` | Python engine: transcription, grouping, layout, burn-in, export.   |
| `shared/` | Font pack, caption presets, emoji and keyword data used by all.    |
| `tools/`  | Maintenance scripts (font pack, test vectors, preset contact sheet).|
| `desktop/`| Electron app that drives the engine (in progress).                 |
| `website/`| Product website (Vite + TypeScript).                                |

## Engine

```bash
python -m venv .venv
. .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -e engine
aicaption-engine info
```

See [engine/README.md](engine/README.md) for the command line, the JSON-lines
protocol used by the app and the library API.

## Website

```bash
cd website && npm install && npm run dev      # http://localhost:5174
```

See [website/README.md](website/README.md) for the build and for how the
pictures and the hero clip are rendered by the engine.

## Tests

```bash
. .venv/bin/activate
python -m pytest engine/tests -q
python tools/render_preset_sheet.py      # visual check of every preset
```

## License

Proprietary - see [LICENSE](LICENSE). The bundled fonts keep their own
licenses under `shared/fonts/licenses/`.
