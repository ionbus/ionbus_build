"""Run the installed command with python -m ionbus_build."""

from __future__ import annotations

from .release import main

if __name__ == "__main__":
    raise SystemExit(main())
