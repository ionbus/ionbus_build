"""Read a project's runtime dependencies without importing the project."""

from __future__ import annotations

import argparse
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Any

from .config import ConfigurationError
from .setup_plan import read

CONDA_NAMES = {
    "duckdb": "python-duckdb",
    "typing-extensions": "typing_extensions",
    "build": "python-build",
}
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
    if files and "dependencies" in project:
        raise ConfigurationError("Choose inline or file dependencies")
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
            # Preserve URL fragments. Only a separated # starts a comment.
            parts = re.split(r"^#|\s+#", line, maxsplit=1)
            value = parts[0]
            comment = parts[1].strip() if len(parts) > 1 else ""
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


def normalize(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name.lower())


def mappings(raw: Any) -> dict[str, str | bool]:
    from .config import _name

    if not isinstance(raw, dict):
        raise ConfigurationError("conda_names must be a TOML table")
    result = {}
    original = {}
    for key, value in raw.items():
        normalized = normalize(_name(key, "conda_names key"))
        if normalized in result:
            raise ConfigurationError(
                f"Duplicate conda_names: {original[normalized]}, {key}"
            )
        original[normalized] = key
        result[normalized] = (
            False if value is False else _name(value, f"conda_names.{key}")
        )
    return result


def translate(
    name: str, alias: str, local: dict[str, str | bool]
) -> tuple[str, str]:
    from .config import _name

    key = normalize(name)
    if alias:
        return (
            "" if alias == "skip" else _name(alias, "Conda name")
        ), "inline"
    if key in local:
        return str(local[key] or ""), "project"
    if key in CONDA_NAMES:
        return CONDA_NAMES[key], "built-in"
    return name.lower(), "default"


def conda_name(name: str, alias: str = "") -> str:
    return translate(name, alias, {})[0]


def constraints(label: str, raw: str) -> str:
    parts = []
    for item in raw.replace(" ", "").split(",") if raw.strip() else []:
        match = re.fullmatch(r"~=([0-9]+(?:\.[0-9]+)+)", item)
        if match:
            numbers = match[1].split(".")[:-1]
            numbers[-1] = str(int(numbers[-1]) + 1)
            parts.extend([">=" + match[1], "<" + ".".join(numbers)])
        elif re.fullmatch(r"(?:>=|<=|==|!=|>|<)[a-zA-Z0-9.*+_-]+", item):
            parts.append(item)
        else:
            raise ConfigurationError(
                f"{label}: unsupported Conda requirement {raw!r}. Use conda_names "
                "to skip it and conda_only for a replacement, or supply a custom recipe."
            )
    return ",".join(parts)


def conda_spec(
    label: str,
    value: str,
    alias: str,
    *,
    local: dict[str, str | bool] | None = None,
    notes: list[str] | None = None,
    python: str = "",
) -> str | None:
    """Never evaluate a Python marker against the build interpreter."""
    match = re.fullmatch(
        r"([a-zA-Z0-9][a-zA-Z0-9._-]*)\s*(.*)", value or alias
    )
    if not match:
        raise ConfigurationError(f"{label}: invalid Conda requirement")
    original, raw = match.groups()
    name, rule = (
        translate(original, alias, local or {})
        if value
        else (original, "conda-only")
    )
    if name and python and ";" in raw:
        # A noarch backport must cover the oldest supported interpreter.
        marker = re.fullmatch(
            r"""(.*?)\s*;\s*python_version\s*<\s*['"](\d+)\.(\d+)['"]""", raw
        )
        minimum = re.match(r">=(\d+)\.(\d+)", python)
        if marker and minimum:
            raw = marker[1]
            if tuple(map(int, minimum.groups())) >= (
                int(marker[2]),
                int(marker[3]),
            ):
                name, rule = "", "runtime minimum"
    if notes is not None:
        notes.append(f"{label}: {original} -> {name or 'SKIPPED'} ({rule})")
    if not name:
        return None
    return (name + " " + constraints(label, raw)).strip()


def expand_extra(
    project: dict, key: str, trail: tuple[str, ...] = ()
) -> list[str]:
    extras = project.get("optional-dependencies", {})
    if not isinstance(extras, dict) or key in trail or key not in extras:
        raise ConfigurationError(f"Unknown or cyclic extra: {key}")
    values = extras[key]
    if not isinstance(values, list) or not all(
        isinstance(x, str) for x in values
    ):
        raise ConfigurationError(f"Invalid extra: {key}")
    deps = []
    for dep in values:
        match = re.fullmatch(r"([\w.-]+)\[([\w., -]+)\]", dep)
        if match and normalize(match[1]) == normalize(project["name"]):
            for child in match[2].split(","):
                deps.extend(
                    expand_extra(project, child.strip(), (*trail, key))
                )
        else:
            deps.append(dep)
    return deps


def _read(
    root: Path, extras: list[str]
) -> tuple[dict, list[tuple[str, str, str]]]:
    if sys.version_info >= (3, 11):
        from tomllib import loads
    else:
        try:
            from tomli import loads
        except ImportError as exc:
            raise ConfigurationError(
                "Install tomli to read pyproject.toml on Python 3.9 or 3.10"
            ) from exc
    try:
        data = loads(read(root, "pyproject.toml") or "")
    except ValueError as exc:
        raise ConfigurationError(f"Invalid pyproject.toml: {exc}") from exc
    project = data.get("project")
    if not isinstance(project, dict) or not project.get("name"):
        raise ConfigurationError("Missing project.name in pyproject.toml")
    files, inline = sources(data)
    if bool(files) != ("dependencies" in project.get("dynamic", [])):
        raise ConfigurationError(
            "Missing or inconsistent dynamic dependency source"
        )
    rows = entries(root, files, inline)
    for extra in extras:
        rows.extend((extra, dep, "") for dep in expand_extra(project, extra))
    return data, rows


def runtime(
    root: Path,
    notes: list[str] | None = None,
    *,
    extras: list[str] | None = None,
    include_conda_only: bool = False,
) -> list[str]:
    data, rows = _read(root, extras or [])
    cfg = data.get("tool", {}).get("ionbus-build", {})
    local = mappings(cfg.get("conda_names", {}))
    if include_conda_only:
        from .recipes import strings

        rows.extend(
            ("conda_only", "", dep)
            for dep in strings(cfg.get("conda", {}), "conda_only")
        )
    return [
        spec
        for row in rows
        if (
            spec := conda_spec(
                *row,
                local=local,
                notes=notes,
                python=data["project"].get("requires-python", ""),
            )
        )
    ]


def command(root: Path, args: argparse.Namespace) -> int:
    if args.install and args.format != "pip":
        raise ConfigurationError("--install requires --format pip")
    if args.format == "conda":
        items = runtime(root, extras=args.extra, include_conda_only=True)
    else:
        _, rows = _read(root, args.extra)
        items = [value.strip() for _, value, _ in rows if value]
    items = list(dict.fromkeys(items))
    if any(
        not re.match(r"[a-zA-Z0-9]", item) or "\n" in item or "\r" in item
        for item in items
    ):
        raise ConfigurationError(
            "Expected one named dependency per entry, without pip options"
        )
    if not items:
        return 0
    if args.format != "pip":
        print("\n".join(items))
        return 0
    cmd = ["-m", "pip", "install", *items]
    if args.install:
        return subprocess.run([sys.executable, *cmd], check=False).returncode
    quote = subprocess.list2cmdline if os.name == "nt" else shlex.join
    print(quote(["python", *cmd]))
    return 0
