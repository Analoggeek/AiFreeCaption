"""Entry point for freezing the engine with PyInstaller.

    python engine/packaging/freeze.py
"""

from aicaption_engine.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
