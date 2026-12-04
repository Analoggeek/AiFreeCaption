"""Entry point for freezing the engine into a single executable (PyInstaller).

    pyinstaller --onefile --name aicaption-engine engine/packaging/entry.py
"""

from aicaption_engine.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
