"""Conservative static checks for Conda recipes. Never execute Jinja."""

from __future__ import annotations

import re
from pathlib import Path

from ..version import _key
from .config import ConfigurationError
from .dependencies import RUN_KEY, conda_name, conda_spec
from .setup_plan import Plan, read

PYTHON_RANGE = re.compile(r">=\d+\.\d+(?:\.\d+)?(?:, *<\d+(?:\.\d+){0,2})?")


def compiled(root: Path, setup: str) -> bool:
    if re.search(r"\b(ext_modules|cythonize|Extension)\b", setup):
        return True
    for extension in ("*.pyx", "*.c", "*.cpp", "*.cxx", "*.so", "*.pyd"):
        for path in root.rglob(extension):
            parts = path.relative_to(root).parts
            if parts[0] not in {"build", "dist"} and not any(
                p.startswith(".") for p in parts
            ):
                return True
    return False


def plan_recipe(
    plan: Plan,
    path: str,
    name: str,
    module: str,
    python: str | None,
    deps: list[tuple[str, str, str]],
    setup: str,
    bootstrap: bool,
) -> None:
    existing = read(plan.root, path)
    if existing is None:
        if compiled(plan.root, setup):
            raise ConfigurationError(
                "Native sources detected. Supply a "
                "platform-specific recipe manually."
            )
        if not python or not PYTHON_RANGE.fullmatch(python):
            raise ConfigurationError(
                "A supported Python range is required to generate a "
                'recipe. Set --requires-python ">=3.9" or review manually.'
            )
        if path != "conda-recipe/meta.yaml":
            raise ConfigurationError(
                "Review the source path and create the custom recipe manually."
            )
        for row in deps:
            try:
                conda_spec(*row, python=python, notes=plan.notes)
            except ConfigurationError as exc:
                plan.review.append(str(exc))
        return
    plan.keep.append(path)
    from .config import load_config

    local = (
        load_config(plan.root).mappings
        if (plan.root / "pyproject.toml").is_file()
        else {}
    )
    active = "\n".join(
        line
        for line in existing.splitlines()
        if not line.lstrip().startswith("#")
    )
    key = f"IONBUS_BUILD_VERSION_{_key(name)}"
    if key not in active:
        plan.review.append(
            f'{path}: use environ["{key}"] for the package version'
        )
    sections: dict[str, set[str]] = {"host": set(), "run": set()}
    section = ""
    indent = 0
    for line in active.splitlines():
        width = len(line) - len(line.lstrip())
        if line.strip() in ("run:", "host:"):
            section = line.strip()[:-1]
            indent = width
        elif section and line.strip():
            if width <= indent:
                section = ""
            elif match := re.match(r"\s*-\s+([\w.-]+)", line):
                sections[section].add(_key(match[1]))
    if not bootstrap and "IONBUS_BUILD" not in sections["host"]:
        plan.review.append(f"{path}: include ionbus-build in host")
    run = sections["run"]
    if "PYTHON" not in run:
        plan.review.append(
            f"{path}: confirm run includes the supported Python runtime"
        )
    for row in deps:
        if RUN_KEY in active:
            try:
                spec = conda_spec(
                    *row, local=local, notes=plan.notes, python=python or ""
                )
                if spec:
                    plan.notes.append(f"Conda run: {spec}")
            except ConfigurationError as exc:
                plan.review.append(str(exc))
            continue
        match = re.match(r"[\w.-]+", row[1] or row[2])
        if not match or row[2] == "skip":
            continue
        dep = conda_name(match[0], row[2]) if row[1] else match[0]
        # Existing recipes may use the original name without an override.
        if not row[2] and _key(match[0]) in run:
            continue
        if _key(dep) not in run:
            plan.review.append(f"{path}: verify Conda run mapping for {dep}")
