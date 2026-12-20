"""IonBus Build. Importing the package never runs Git or build tools."""

from __future__ import annotations

from importlib import import_module

try:
    __version__ = import_module("._version", __name__).__version__
except ModuleNotFoundError as exc:
    if exc.name != f"{__name__}._version":
        raise
    __version__ = "unknown"
