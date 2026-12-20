"""Resolve build versions on Python 3.11+ without external dependencies."""

from __future__ import annotations

import ast
import os
import re
import sys
from email.parser import BytesHeaderParser
from pathlib import Path

from .tags import (
    InvalidTagError,
    NoPreviousTagError,
    VersionNotFoundError,
    _git,
    _head_tag,
    _parse,
    _previous_tag,
)

_BUILD = re.compile(
    r"[0-9]+(?:\.[0-9]+)*(?:rc[0-9]+)?(?:\.dev[0-9]+\+g[0-9a-f]+)?"
)


def _key(name: str) -> str:
    return re.sub(r"[-_.]+", "_", name).upper()


def _archive_version(root: Path, target: Path) -> str | None:
    info = root / "PKG-INFO"
    if info.is_file():
        value = (
            BytesHeaderParser().parsebytes(info.read_bytes()).get("Version")
        )
        if value:
            return str(value)
    if target.is_file():
        for node in ast.parse(target.read_text(encoding="utf-8")).body:
            if (
                isinstance(node, ast.Assign)
                and any(
                    isinstance(t, ast.Name) and t.id == "__version__"
                    for t in node.targets
                )
                and isinstance(node.value, ast.Constant)
                and isinstance(node.value.value, str)
            ):
                return node.value.value
    return None


def _checkout_version(root: Path, prefix: str) -> str:
    exact = _head_tag(root, prefix)
    if exact:
        return exact.removeprefix(prefix)
    try:
        tag = _previous_tag(root, prefix)
    except NoPreviousTagError as exc:
        raise VersionNotFoundError(
            "No release tag for development build"
        ) from exc
    parts, rc = _parse(tag, prefix)
    if rc is None:
        parts = (*parts[:-1], parts[-1] + 1)
    base = ".".join(map(str, parts))
    if rc is not None:
        base += f"rc{rc+1}"
    distance = _git(root, "rev-list", "--count", f"refs/tags/{tag}..HEAD")
    commit = _git(root, "rev-parse", "--short", "HEAD")
    return f"{base}.dev{distance}+g{commit}"


def get_version(
    version_file: str | Path = "_version.py",
    *,
    project_root: str | Path = ".",
) -> str:
    """Resolve and write the version for the distribution in pyproject.toml."""
    if sys.version_info < (3, 11):
        raise RuntimeError("Building packages requires Python 3.11 or later.")
    import tomllib

    root = Path(project_root).resolve()
    target = (root / version_file).resolve()
    if Path(version_file).is_absolute() or not target.is_relative_to(root):
        raise ValueError("version_file must be relative to the project root")
    with (root / "pyproject.toml").open("rb") as stream:
        config = tomllib.load(stream)
    name = _key(config["project"]["name"])
    settings = (
        config.get("tool", {}).get("ionbus-build", {}).get("version", {})
    )
    version = os.environ.get(f"IONBUS_BUILD_VERSION_{name}")
    if version is None and _key(os.environ.get("PKG_NAME", "")) == name:
        version = os.environ.get("PKG_VERSION")
    if version is None:
        if (root / ".git").exists() and Path(
            _git(root, "rev-parse", "--show-toplevel")
        ).resolve() == root:
            version = _checkout_version(root, settings.get("tag_prefix", ""))
        else:
            version = _archive_version(root, target)
    if version is None:
        raise VersionNotFoundError(f"No version for {name}")
    if not _BUILD.fullmatch(version):
        raise InvalidTagError(f"Invalid build version {version!r}")
    content = f'__version__ = "{version}"\n'
    if not target.exists() or target.read_text(encoding="utf-8") != content:
        target.write_text(content, encoding="utf-8")
    return version
