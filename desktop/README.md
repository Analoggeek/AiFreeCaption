# AI Caption Pro - desktop

The Electron app: open a video, transcribe it locally, pick a caption style,
edit the captions and export a captioned video or subtitle files. It is a
thin UI over the Python engine in `../engine` and never sends anything to a
server.

## Requirements

- Node 22.12 or newer
- The engine installed in the repository checkout (`../.venv`, see
  `../engine/README.md`); FFmpeg comes from `imageio-ffmpeg`

## Develop

```bash
npm install            # downloads the Electron binary from GitHub releases
npm run dev            # Vite + Electron; Electron restarts when src/main changes
npm run dev:browser    # Vite only, with /__bridge endpoints: open the URL in a browser
```

`dev:browser` needs no Electron binary. The UI then runs against the same
engine through the dev server, which is handy on machines where Electron
cannot start; file dialogs become a path prompt there.

## Check

```bash
npm run typecheck      # renderer and main process
npm run build          # dist/main (tsc) and dist/renderer (Vite)
npm run smoke:bridge   # how the packaged app finds and starts its engine
npm run smoke:ui       # with `npm run dev:browser` running in another terminal
```

`smoke:ui` mounts the real UI in jsdom and drives it against the real engine:
it opens the demo clip, switches the style, edits a caption and exports a
video and an SRT file.

## Package

```bash
python ../engine/packaging/freeze.py   # PyInstaller -> build/engine/
npm run dist                           # electron-builder -> release/
```

The first step freezes the Python engine into `build/engine/`; it needs the
engine's dependencies and PyInstaller (`pip install -r ../engine/requirements.txt
pyinstaller`) and has to run on the platform it targets. `npm run dist` then
builds the app and writes the installers to `release/`:

| Platform | Output |
| --- | --- |
| Windows | `AI-Caption-Pro-1.1.0-x64.exe` (NSIS) |
| macOS | `AI-Caption-Pro-1.1.0-arm64.dmg` (Apple Silicon), `AI-Caption-Pro-1.1.0-x64.dmg` (Intel) |
| Linux | `AI-Caption-Pro-1.1.0-x86_64.AppImage`, `AI-Caption-Pro-1.1.0-amd64.deb` |

The app starts the engine from its own resources folder
(`engine/aicaption-engine/aicaption-engine`); the workflow starts that
packaged engine too, so a release cannot ship with a path the app cannot
start.

`../shared` (fonts, presets, emoji data) and the demo clip are copied into the
app's resources automatically. The icon is `build/icon.png`
(`python scripts/make-icon.py` redraws it). The installers are not code
signed.

`.github/workflows/build-installers.yml` runs the whole pipeline on all three
platforms: run it from the Actions tab, or push a `v*` tag to publish a
release.

## Layout

| Path                 | What it does                                                        |
| -------------------- | ------------------------------------------------------------------- |
| `src/main/bridge.ts` | Finds and runs the engine, parses its JSON lines, guards local files |
| `src/main/handlers.ts` | The bridge methods, independent of Electron                        |
| `src/main/media.ts`  | Range-capable streaming of allowed local files                       |
| `src/main/ipc.ts`    | IPC, dialogs and the `media://` protocol                             |
| `src/preload/`       | `window.aicaption`: the only code the renderer can reach             |
| `src/renderer/`      | React UI (Vite, Tailwind); state in `store.ts`                       |
| `src/shared/`        | Types of the engine protocol and of the bridge API                   |
| `scripts/`           | Dev launcher, dev-server bridge, smoke tests                         |

The renderer runs with `contextIsolation`, `sandbox` and no Node integration.
It cannot touch the file system: every engine run, dialog and file goes
through the bridge, and the `media://` protocol only serves files the user
picked or the engine wrote.

## Known gaps

- The Electron binary could not be downloaded in the build sandbox, so the
  app has been verified through the browser preview and the jsdom smoke test
  but not yet launched as a desktop window.
- Videos that store rotation in their metadata (phone footage) are treated as
  unrotated.
- The engine's speech models are downloaded on first use from Hugging Face.
