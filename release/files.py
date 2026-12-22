"""File selection shared by generated setup.py and read-only previews."""

from __future__ import annotations

import os
from fnmatch import fnmatchcase
from hashlib import sha256
from pathlib import Path
from typing import Any

from .config import ConfigurationError

LIST_KEYS = {
    "include_extensions",
    "include_files",
    "exclude_directories",
    "exclude_files",
}
KEYS = LIST_KEYS | {"include_readmes"}
SKIP = {"build", "dist", "__pycache__", "venv", "node_modules"}


def rules(settings: dict[str, Any]) -> dict[str, list[str]]:
    result = {}
    if not isinstance(settings.get("include_readmes", True), bool):
        raise ConfigurationError("include_readmes must be a boolean")
    for key in LIST_KEYS:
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


def _excluded_dir(path: Path, exclusions: list[str]) -> bool:
    return path.name in exclusions or path.as_posix() in exclusions


def _excluded_file(path: Path, patterns: list[str]) -> bool:
    return any((Path("/") / path).match("/" + p) for p in patterns)


def selected(base: Path, settings: dict[str, Any]) -> dict[str, str]:
    """Paths are relative to the import root. Never follow symlinks."""
    cfg = rules(settings)
    excluded = cfg["exclude_directories"]
    readmes = settings.get("include_readmes", True)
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
            and not _excluded_dir((folder / d).relative_to(base), excluded)
        )
        for name in sorted(files):
            path = folder / name
            rel = path.relative_to(base)
            key = rel.as_posix()
            if key == "setup.py" or path.is_symlink() or not path.is_file():
                continue
            if key in {"__init__.py", "_version.py"}:
                result[key] = "package"
            elif _excluded_file(rel, cfg["exclude_files"]):
                continue
            elif name.endswith(".py"):
                result[key] = "Python"
            elif readmes and fnmatchcase(name.casefold(), "readme*.md"):
                result[key] = "README (default)"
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
    from setuptools.command.build import build
    from setuptools.command.build_py import build_py
    from setuptools.command.egg_info import egg_info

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

    cfg = rules(settings)

    def keep_source(filename: str) -> bool:
        path = Path(filename)
        if path.is_relative_to(base):
            path = path.relative_to(base)
        if path.as_posix() in paths:
            return True
        if any(
            _excluded_dir(d, cfg["exclude_directories"]) for d in path.parents
        ):
            return False
        # Keep source-only build inputs such as setup.py and project metadata.
        return (
            path.suffix != ".py"
            or path == Path("setup.py")
            or not _excluded_file(path, cfg["exclude_files"])
        )

    class SelectedEggInfo(egg_info):
        def find_sources(self) -> None:
            # Setuptools adds tests/test*.py independently of build_py.
            super().find_sources()
            files = self.filelist.files
            kept = [name for name in files if keep_source(name)]
            if len(kept) != len(files):
                files[:] = kept
                sources = Path(self.egg_info) / "SOURCES.txt"
                self.write_file(
                    "manifest",
                    str(sources),
                    "\n".join(Path(name).as_posix() for name in kept),
                )

    class SelectedBuildDir(build):
        def finalize_options(self) -> None:
            # A direct wheel build copies the whole cached build_lib tree.
            # Never reuse a tree populated by a different file selection.
            if self.build_purelib is None:
                listing = "\0".join([module, directory, *sorted(paths)])
                key = sha256(listing.encode()).hexdigest()[:16]
                self.build_purelib = os.path.join(
                    self.build_base, f"lib-{key}"
                )
            super().finalize_options()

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
        "cmdclass": {
            "build": SelectedBuildDir,
            "build_py": SelectedBuild,
            "egg_info": SelectedEggInfo,
        },
    }
