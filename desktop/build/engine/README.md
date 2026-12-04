# Bundled engine

`npm run dist` copies everything in this folder to `resources/engine/` of the
installed app. The main process looks there for the engine: either
`aicaption-engine[.exe]` (a single file) or
`aicaption-engine/aicaption-engine[.exe]` (a PyInstaller folder).

The folder is empty until the engine has been frozen for the target platform:

```bash
python engine/packaging/freeze.py
```

Run it on the platform you are building for, with the engine's dependencies
(`pip install -r engine/requirements.txt`) and PyInstaller installed. The whole
pipeline - freeze, check the frozen engine, build the app, package - is in
`.github/workflows/build-installers.yml`.
