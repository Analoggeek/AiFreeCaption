# AiFreeCaption

Free, offline AI captions for video. Everything runs on your own machine: no
account, no upload, no watermark.

The repository root holds the built product website, which GitHub Pages
serves; its source (Vite + TypeScript) is in `src/` and `public/`. The rest of
the product lives in folders:

| Folder     | What it is                                                        |
| ---------- | ----------------------------------------------------------------- |
| `engine/`  | Python engine: transcription, grouping, layout, burn-in, export.   |
| `shared/`  | Font pack, caption presets, emoji and keyword data used by all.    |
| `tools/`   | Maintenance scripts (font pack, test vectors, preset contact sheet).|
| `desktop/` | Electron app that drives the engine (in progress).                 |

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

The source is in `src/` and `public/`. `npm run build` writes the site to
`dist/` and then copies it to the repository root (`index.html`, `assets/`,
`fonts/`, `media/`, `previews/`, `backdrops/`, `og.jpg`, `favicon.svg`),
because GitHub Pages serves the root of the `main` branch as it is. Those
root files are generated: edit `src/` or `public/`, run `npm run build` and
commit the result.

```bash
npm install
npm run dev        # http://localhost:5174
npm run build      # type-checks, builds, publishes to the repository root
npm run preview    # serves dist/ on http://localhost:4174
```

Node 22.12 or newer. The build uses relative asset paths, so the site works
from any folder or sub-path (it is published at `/AiFreeCaption/`).

| Path                          | What it is                                                              |
| ----------------------------- | ----------------------------------------------------------------------- |
| `src/index.html`              | All copy and markup                                                     |
| `src/styles.css`              | The whole design                                                        |
| `src/gallery.ts`              | Style gallery: backdrop switch, auto-emoji switch, frame-by-frame stage |
| `src/data.ts`                 | Presets, read from `shared/caption-styles.json`                         |
| `src/release.ts`              | The published installers the main download button points to             |
| `src/generated/previews.json` | Which preview frames belong to which preset (written by the script)     |
| `public/previews/`            | Transparent frames from the engine, one per word of each preset's text  |
| `public/media/`               | Hero clip, its poster and the app screenshots                           |
| `public/backdrops/`           | AI-generated backdrops, 1280x720                                        |
| `public/fonts/`               | Latin subsets of the shared font pack                                   |
| `scripts/render_media.py`     | Renders all of the above with the engine                                |
| `scripts/publish.mjs`         | Copies `dist/` to the repository root                                   |

### Media

`scripts/render_media.py` runs `aicaption_engine.cli`, the same code the app
uses. Run it from the repository root with the virtualenv active:

```bash
python scripts/render_media.py              # backdrops, fonts, previews, hero clip, og card
python scripts/render_media.py previews     # only the gallery frames
python scripts/render_media.py screens --screenshots a.png b.png
```

The gallery plays a preset by flipping through one frame per word, which is
how the engine animates it; `Auto emoji` swaps in the frames rendered with
`--emoji`. The app screenshots were captured from the running desktop app
(`npm run dev:browser`) at 1440x900.

`og:image` in `index.html` is a relative path; set it to the full URL once
the domain is known.

## Tests

```bash
. .venv/bin/activate
python -m pytest engine/tests -q
python tools/render_preset_sheet.py      # visual check of every preset
```

## License

Proprietary - see [LICENSE](LICENSE). The bundled fonts keep their own
licenses under `shared/fonts/licenses/`.
