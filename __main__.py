"""Run with python . from a checkout or python -m ionbus_build."""

from __future__ import annotations

import sys
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path


def load_checkout() -> None:
    """Resolve the flat package from this directory under any clone name."""
    root = Path(__file__).resolve().parent
    spec = spec_from_file_location(
        "ionbus_build",
        root / "__init__.py",
        submodule_search_locations=[str(root)],
    )
    if not spec or not spec.loader:
        raise ImportError(f"Cannot load ionbus_build from {root}")
    package = module_from_spec(spec)
    sys.modules[spec.name] = package
    spec.loader.exec_module(package)


if not __package__:
    load_checkout()


if __name__ == "__main__":
    from ionbus_build.release import main

    raise SystemExit(main())
