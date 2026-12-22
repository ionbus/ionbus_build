"""Resolve a package directory consistently in setup previews and builds."""

from __future__ import annotations

from pathlib import Path

from .config import ConfigurationError
from .setup_plan import safe_path


def package_root(root: Path) -> Path | None:
    """Return a relative path, or None for a new empty flat package."""
    flat = safe_path(root, "__init__.py").is_file()
    src = safe_path(root, "src")
    packages = (
        [
            p.relative_to(root)
            for p in src.iterdir()
            if p.is_dir() and (p / "__init__.py").is_file()
        ]
        if src.is_dir()
        else []
    )
    if flat and not packages:
        return Path(".")
    if not flat and len(packages) == 1:
        safe_path(root, (packages[0] / "__init__.py").as_posix())
        return packages[0]
    if (
        not flat
        and not src.exists()
        and not any(
            p.is_dir() and (p / "__init__.py").is_file()
            for p in root.iterdir()
            if not p.name.startswith(".")
        )
    ):
        return None
    raise ConfigurationError(
        "Expected __init__.py at the root or one "
        "src/<package>/__init__.py. Review package discovery manually."
    )
