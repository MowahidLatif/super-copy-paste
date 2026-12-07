"""PyInstaller entry point (absolute import; the package's __main__ uses a relative one)."""
import sys

from supercopypaste.cli import main

sys.exit(main())
