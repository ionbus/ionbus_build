"""Check actual Git tracking and ignore behavior without changing the index."""

from __future__ import annotations

import shlex
import subprocess
from pathlib import Path

from ..tags import _git
from . import templates
from .config import ConfigurationError
from .files import selected
from .setup_plan import Plan, read


def ignored(root: Path, name: str) -> str:
    result = subprocess.run(
        ["git", "check-ignore", "--no-index", "-v", "-z", "--stdin"],
        input=name + "\0",
        check=False,
        cwd=root,
        capture_output=True,
        text=True,
    )
    if result.returncode == 1:
        return ""
    if result.returncode:
        raise ConfigurationError(result.stderr)
    source, _, pattern, *_ = result.stdout.split("\0")
    return "" if pattern.startswith("!") else source


def check_ignore(plan: Plan, version: str, tracked: set[str]) -> None:
    name = ".gitignore"
    current = read(plan.root, name)
    template = templates.ignores(version)
    if version in tracked:
        plan.review.append(
            f"{version} is generated. Remove it from Git tracking."
        )
    if not ignored(plan.root, version):
        plan.notes.append(f"Builds create {version}. Ignore it in Git.")
    if current is None:
        plan.add(name, template)
        return
    plan.keep.append(name)
    missing = []
    for rule in template.splitlines():
        if rule.startswith("#") or not rule:
            continue
        sample = rule.lstrip("/").replace("*", "example")
        source = ignored(plan.root, sample)
        if (
            source
            and not Path(source).is_absolute()
            and not source.startswith(".git/")
        ):
            continue
        if source:
            plan.notes.append(f"{sample} ignored only by {source}")
            if sample != version:
                continue
        missing.append(rule)
    if missing:
        plan.review.append(f"{name}: add {' '.join(missing)}")
        plan.patches[name] = (
            current,
            current.rstrip("\n") + "\n" + "\n".join(missing) + "\n",
        )


def inspect_inputs(
    plan: Plan,
    module: str,
    src: bool,
    version: str,
    settings: dict,
    setup: str,
    preview: bool,
    checking: bool,
) -> None:
    root = plan.root
    tracked = set(_git(root, "ls-files", "-z").split("\0"))
    check_ignore(plan, version, tracked)
    inputs = set(plan.keep)
    inputs.discard(version)
    prefix = f"src/{module}/" if src else ""
    managed = "package_options(" in setup
    if preview or managed:
        paths = selected(root / prefix, settings)
        paths.setdefault("__init__.py", "package")
        paths["_version.py"] = "generated at build"
        if preview and not managed:
            plan.notes.append(
                "Candidate files only. Custom setup.py controls the wheel."
            )
        for key, reason in sorted(paths.items()):
            name = prefix + key
            if managed and name != version:
                inputs.add(name)
            if preview:
                status = ""
                if name in plan.files and name != version:
                    status = ", planned"
                elif name not in tracked and name != version:
                    status = ", untracked"
                plan.notes.append(f"FILE {module}/{key} ({reason}{status})")
    missing = sorted(inputs - tracked - plan.files.keys())
    if missing:
        messages = plan.review if checking else plan.notes
        messages.append("Track for a fresh clone: " + ", ".join(missing))
        for name in missing:
            if ignored(root, name):
                messages.append(
                    f"{name} is ignored. To include it use "
                    f"git add -f -- {shlex.quote(name)}"
                )
