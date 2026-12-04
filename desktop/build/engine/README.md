# Bundled engine

`npm run dist` copies everything in this folder to `resources/engine/` of the
installed app, where the main process looks for `aicaption-engine` (or
`aicaption-engine.exe` on Windows).

The folder is empty until the engine has been frozen for the target platform:

```bash
. .venv/bin/activate
pip install pyinstaller
pyinstaller --noconfirm --onefile --name aicaption-engine \
  --collect-all faster_whisper --collect-all ctranslate2 --collect-all av \
  --collect-all onnxruntime --collect-all tokenizers \
  --paths engine --hidden-import aicaption_engine.cli \
  --distpath desktop/build/engine engine/packaging/entry.py
```

`engine/packaging/entry.py` is a small script that calls
`aicaption_engine.cli.main()`. The frozen build has not been produced or
tested yet.
