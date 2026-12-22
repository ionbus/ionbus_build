"""IonBus Build command entry point. Keep imports safe on Python 3.9."""

from __future__ import annotations

import sys


def main() -> int:
    """Load release tools only on a supported interpreter."""
    if sys.version_info < (3, 11) and sys.argv[1:2] != ["dependencies"]:
        sys.stderr.write(
            "IonBus Build commands require Python 3.11 or later.\n"
        )
        return 2
    from .cli import run

    return run(sys.argv[1:])
