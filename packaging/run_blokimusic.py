"""Entry point for PyInstaller (a package __main__ cannot be frozen directly: relative imports)."""
from blokimusic.__main__ import main

if __name__ == '__main__':
    raise SystemExit(main())
