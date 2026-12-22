"""File selection shared by generated setup.py and read-only previews."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from .config import ConfigurationError

KEYS = {
    "include_extensions",
    "include_files",
    "exclude_directories",
    "exclude_files",
}
SKIP = {"build", "dist", "__pycache__", "venv", "node_modules"}


def rules(settings: dict[str, Any]) -> dict[str, list[str]]:
    result = {}
    for key in KEYS:
        values = settings.get(key, [])
        if not isinstance(values, list):
            raise ConfigurationError(f"Expected a list for {key}")
        for value in values:
            if (
                not isinstance(value, str)
                or not Path(value).parts
                or "\\" in value
                or Path(value).anchor
                or ".." in Path(value).parts
                or (key == "include_extensions" and not value.startswith("."))
            ):
                raise ConfigurationError(f"Invalid {key} entry: {value!r}")
        result[key] = values
    return result


def selected(base: Path, settings: dict[str, Any]) -> dict[str, str]:
    """Paths are relative to the import root. Never follow symlinks."""
    cfg = rules(settings)
    excluded = cfg["exclude_directories"]
    result = {}
    for current, dirs, files in os.walk(base):
        folder = Path(current)
        dirs[:] = sorted(
            d
            for d in dirs
            if not d.startswith(".")
            and d not in SKIP
            and not d.endswith((".egg-info", "-bld"))
            and not (folder / d).is_symlink()
            and d not in excluded
            and (folder / d).relative_to(base).as_posix() not in excluded
        )
        for name in sorted(files):
            path = folder / name
            rel = path.relative_to(base)
            key = rel.as_posix()
            if key == "setup.py" or path.is_symlink() or not path.is_file():
                continue
            if key in {"__init__.py", "_version.py"}:
                result[key] = "package"
            elif any(
                (Path("/") / rel).match("/" + p) for p in cfg["exclude_files"]
            ):
                continue
            elif name.endswith(".py"):
                result[key] = "Python"
            elif name.endswith(tuple(cfg["include_extensions"])):
                result[key] = "extension"
            elif any(
                (Path("/") / rel).match("/" + p) for p in cfg["include_files"]
            ):
                result[key] = "include_files"
    return result


def package_options(module: str, directory: str = ".") -> dict[str, Any]:
    """Return explicit setuptools inputs, including namespace directories."""
    import sys

    if sys.version_info < (3, 11):
        raise RuntimeError("Building packages requires Python 3.11+")
    import tomllib
    from setuptools.command.build_py import build_py

    with Path("pyproject.toml").open("rb") as stream:
        settings = (
            tomllib.load(stream).get("tool", {}).get("ionbus-build", {})
        )
    base = Path(directory)
    paths = selected(base, settings)
    packages = {module}
    data = []
    for key in paths:
        path = Path(key)
        if key.endswith(".py") and all(
            part.isidentifier() for part in path.with_suffix("").parts
        ):
            packages.add(".".join((module, *path.parent.parts)))
        else:
            data.append(str(base / key))

    class SelectedBuild(build_py):
        def find_data_files(self, package: str, src_dir: str) -> list[str]:
            # Setuptools otherwise automatically adds .pyi and py.typed.
            return data if package == module else []

        def find_package_modules(
            self, package: str, package_dir: str
        ) -> list:
            return [
                item
                for item in super().find_package_modules(package, package_dir)
                if Path(item[2]).relative_to(base).as_posix() in paths
            ]

    return {
        "packages": sorted(packages),
        "package_dir": {module: directory},
        "include_package_data": False,
        "cmdclass": {"build_py": SelectedBuild},
    }
