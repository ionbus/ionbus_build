"""Read a project's runtime dependencies without importing the project."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from .config import ConfigurationError
from .setup_plan import read

CONDA_NAMES = {"duckdb": "python-duckdb"}
REQ = "requirements.txt"
RUN_KEY = "IONBUS_BUILD_CONDA_RUN"


def sources(data: dict[str, Any]) -> tuple[list[str], list[str]]:
    project = data.get("project", {})
    inline = project.get("dependencies", [])
    spec = data.get("tool", {}).get("setuptools", {}).get("dynamic", {})
    files = spec.get("dependencies", {}).get("file", [])
    if isinstance(files, str):
        files = [files]
    for values in (files, inline):
        if not isinstance(values, list) or not all(
            isinstance(x, str) for x in values
        ):
            raise ConfigurationError("Expected a list of dependency strings")
    return files, inline


def entries(
    root: Path, files: list[str], inline: list[str]
) -> list[tuple[str, str, str]]:
    result = [("pyproject.toml", dep, "") for dep in inline]
    for name in files:
        content = read(root, name)
        if content is None:
            raise ConfigurationError(f"Missing runtime requirements: {name}")
        for number, line in enumerate(content.splitlines(), 1):
            value, _, comment = line.partition("#")
            comment = comment.strip()
            label = f"{name}:{number}"
            if value.strip():
                alias = (
                    comment.removeprefix("conda:").strip()
                    if comment.startswith("conda:")
                    else ""
                )
                result.append((label, value.strip(), alias))
            elif comment.startswith("conda-only:"):
                result.append((label, "", comment.split(":", 1)[1].strip()))
    return result


def conda_name(name: str, alias: str = "") -> str:
    """Explicit overrides take precedence over shared name translations."""
    return alias or CONDA_NAMES.get(name.lower(), name.lower())


def conda_spec(label: str, value: str, alias: str) -> str | None:
    """Convert only unambiguous noarch requirements. Never evaluate markers."""
    if value and alias == "skip":
        return None
    match = re.fullmatch(
        r"([a-zA-Z0-9][a-zA-Z0-9._-]*)\s*(.*)", value or alias
    )
    if not match or (
        match[2]
        and not all(
            re.fullmatch(
                r"(?:>=|<=|==|!=|>|<)\s*[a-zA-Z0-9.*+_-]+", item.strip()
            )
            for item in match[2].split(",")
        )
    ):
        raise ConfigurationError(
            f"{label}: unsupported Conda requirement. Use # conda: skip "
            "and a # conda-only: replacement or a custom recipe."
        )
    name, constraint = match.groups()
    if value:
        name = conda_name(name, alias)
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]*", name):
        raise ConfigurationError(f"{label}: invalid Conda name {name!r}")
    return (name.lower() + " " + "".join(constraint.split())).strip()


def runtime(root: Path) -> list[str]:
    import sys

    if sys.version_info < (3, 11):
        raise RuntimeError("Building packages requires Python 3.11+")
    import tomllib

    data = tomllib.loads(read(root, "pyproject.toml") or "")
    files, inline = sources(data)
    if files and "dependencies" not in data["project"].get("dynamic", []):
        raise ConfigurationError(
            "Declare dynamic dependencies for file inputs"
        )
    if "dependencies" in data["project"].get("dynamic", []) and not files:
        raise ConfigurationError("Missing dynamic dependency source")
    return [
        spec
        for row in entries(root, files, inline)
        if (spec := conda_spec(*row))
    ]
