"""A setup plan contains every proposed write before creation starts."""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass, field
from pathlib import Path

from .config import BACKEND, BACKEND_MINIMUM, ConfigurationError


def safe_path(root: Path, name: str) -> Path:
    relative = Path(name)
    if not relative.parts or relative.anchor or ".." in relative.parts:
        raise ConfigurationError(f"Unsafe project path: {name}")
    path = root
    for part in relative.parts:
        path /= part
        if path.is_symlink() or path.resolve().parent != path.parent:
            raise ConfigurationError(f"Unsafe project path: {path}")
    return path


def read(root: Path, name: str) -> str | None:
    path = safe_path(root, name)
    if not path.exists():
        return None
    if not path.is_file():
        raise ConfigurationError(f"Expected a regular file: {name}")
    return path.read_text(encoding="utf-8")


@dataclass
class Plan:
    root: Path
    files: dict[str, str] = field(default_factory=dict)
    keep: list[str] = field(default_factory=list)
    review: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    patches: dict[str, tuple[str, str]] = field(default_factory=dict)

    def add(self, name: str, content: str) -> None:
        path = safe_path(self.root, name)
        for parent in path.parents:
            if parent == self.root:
                break
            if parent.exists() and not parent.is_dir():
                raise ConfigurationError(f"Expected a directory: {parent}")
        if path.exists():
            raise ConfigurationError(f"Will not overwrite {name}")
        self.files[name] = content
        self.patches[name] = ("", content)

    def write(self) -> None:
        for name, content in self.files.items():
            path = safe_path(self.root, name)
            path.parent.mkdir(parents=True, exist_ok=True)
            with safe_path(self.root, name).open(
                "x", encoding="utf-8"
            ) as stream:
                stream.write(content)
            print("CREATED", name)

    def report(self, diff: bool) -> None:
        for name in self.keep:
            print("KEEP", name)
        for name, content in self.files.items():
            print("CREATE", name)
            for number, line in enumerate(content.splitlines(), 1):
                if re.match(r"\s*# (CHECK|EDIT|OPTIONAL) ", line):
                    print(f"  {name}:{number} {line.strip()[2:]}")
        for note in self.notes:
            print("NOTE", note)
        for problem in self.review:
            print("REVIEW", problem)
        if diff:
            for name, (before, after) in self.patches.items():
                print(
                    "".join(
                        difflib.unified_diff(
                            before.splitlines(True),
                            after.splitlines(True),
                            fromfile=(
                                "/dev/null"
                                if name in self.files
                                else f"a/{name}"
                            ),
                            tofile=f"b/{name}",
                        )
                    ),
                    end="",
                )


def suggest_metadata(plan: Plan, raw: str, data: dict, conda: bool) -> None:
    """Offer only simple TOML edits whose parsed result can be checked."""
    import sys

    if sys.version_info < (3, 11):
        return
    from copy import deepcopy

    import tomllib

    proposed = raw
    expected = deepcopy(data)
    requirements = expected.get("build-system", {}).get("requires")
    if requirements is not None and not any(
        re.match(r"ionbus[-_]build\b", r, re.IGNORECASE) for r in requirements
    ):
        # Restrict automated suggestions to a single-line array.
        match = re.search(
            r"(?m)^requires\s*=\s*\[([^\n]*)\]\s*(?:#.*)?$", raw
        )
        if match:
            pos = match.end(1)
            sep = (
                ", "
                if match[1].strip() and not match[1].rstrip().endswith(",")
                else ""
            )
            backend = expected["build-system"].get("build-backend")
            minimum = (
                BACKEND_MINIMUM if conda or backend == BACKEND else "1.0.2.0"
            )
            helper = f"ionbus-build>={minimum},<2"
            proposed = raw[:pos] + sep + f'"{helper}"' + raw[pos:]
            requirements.append(helper)
    if conda and "ionbus-build" not in data.get("tool", {}):
        proposed = (
            proposed.rstrip() + "\n\n[tool.ionbus-build]\n"
            'conda_channels = ["conda-forge", "ionbus"]\n'
        )
        expected.setdefault("tool", {})["ionbus-build"] = {
            "conda_channels": ["conda-forge", "ionbus"]
        }
    if conda:
        settings = expected["tool"]["ionbus-build"]
        if not any(
            k in settings for k in ("conda", "conda_recipe", "conda_outputs")
        ):
            proposed = proposed.rstrip() + "\n\n[tool.ionbus-build.conda]\n"
            settings["conda"] = {}
    if proposed == raw:
        return
    try:
        if tomllib.loads(proposed) == expected:
            plan.patches["pyproject.toml"] = (raw, proposed)
    except tomllib.TOMLDecodeError:
        return
