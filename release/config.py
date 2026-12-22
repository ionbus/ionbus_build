"""Read project metadata and validate build and release settings."""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..tags import (
    IonBusBuildError,
    MarkerMatching,
    UnknownMarker,
    VersionPolicy,
    VersionRules,
)

_NAME = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9_.-]*[A-Za-z0-9])?")


class ConfigurationError(IonBusBuildError, ValueError):
    """Invalid project metadata or release settings."""


@dataclass(frozen=True)
class Config:
    root: Path
    name: str
    import_name: str
    policy: VersionPolicy
    recipe: Path
    channels: tuple[str, ...]
    account: str | None
    outputs: tuple[str, ...]
    remote: str
    branch: str


def _table(value: Any, section: str, keys: set[str]) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ConfigurationError(f"{section} must be a TOML table")
    if unknown := value.keys() - keys:
        raise ConfigurationError(
            f"Unknown {section} settings: {', '.join(sorted(unknown))}"
        )
    return value


def _name(value: Any, field: str) -> str:
    if not isinstance(value, str) or not _NAME.fullmatch(value):
        raise ConfigurationError(f"Invalid {field}")
    return value


def _names(values: Any, field: str) -> tuple[str, ...]:
    if not isinstance(values, list) or not values:
        raise ConfigurationError(f"{field} must be a nonempty array of names")
    result = tuple(_name(v, field) for v in values)
    if len(set(result)) != len(result):
        raise ConfigurationError(f"Duplicate {field}")
    return result


def _policy(value: Any) -> VersionPolicy:
    raw = _table(value, "version", set(VersionPolicy.__dataclass_fields__))
    prefix = raw.get("tag_prefix", "")
    if not isinstance(prefix, str) or (
        prefix
        and (
            not re.fullmatch(r"[\w./+-]+", prefix)
            or prefix.startswith(("-", "/", "."))
            or ".." in prefix
            or "//" in prefix
            or "/." in prefix
            or ".lock/" in prefix
        )
    ):
        raise ConfigurationError("Invalid tag_prefix")
    ignore = raw.get("ignore_issue_references", True)
    if not isinstance(ignore, bool):
        raise ConfigurationError("ignore_issue_references must be a boolean")
    try:
        return VersionPolicy(
            rules=VersionRules(raw.get("rules", "standard")),
            tag_prefix=prefix,
            marker_matching=MarkerMatching(
                raw.get("marker_matching", "exact")
            ),
            unknown_markers=UnknownMarker(
                raw.get("unknown_markers", "raise")
            ),
            ignore_issue_references=ignore,
        )
    except ValueError as exc:
        raise ConfigurationError(str(exc)) from exc


def load_config(root: Path) -> Config:
    """Load one project. The neutral profile has no upload account."""
    if sys.version_info < (3, 11):
        raise RuntimeError(
            "Loading build configuration requires Python 3.11+"
        )
    import tomllib

    root = root.resolve()
    with (root / "pyproject.toml").open("rb") as stream:
        try:
            data = tomllib.load(stream)
        except tomllib.TOMLDecodeError as exc:
            raise ConfigurationError(
                f"Invalid pyproject.toml: {exc}"
            ) from exc
    project = data.get("project")
    if not isinstance(project, dict):
        raise ConfigurationError("Missing [project] table")
    name = _name(project.get("name"), "project.name")
    tool = data.get("tool", {})
    if not isinstance(tool, dict):
        raise ConfigurationError("Expected a [tool] table")
    from .files import KEYS, rules

    cfg = _table(
        tool.get("ionbus-build", {}),
        "ionbus-build",
        {
            *KEYS,
            "profile",
            "version",
            "import_name",
            "conda_recipe",
            "conda_channels",
            "anaconda_user",
            "conda_outputs",
            "remote",
            "branch",
        },
    )
    rules(cfg)
    profile = cfg.get("profile", "default")
    if profile not in ("default", "ionbus"):
        raise ConfigurationError("Expected profile 'default' or 'ionbus'")
    ionbus = profile == "ionbus"
    module = cfg.get("import_name", name.replace("-", "_"))
    if not isinstance(module, str) or not all(
        x.isidentifier() for x in module.split(".")
    ):
        raise ConfigurationError("Invalid import_name")
    recipe = cfg.get("conda_recipe", "conda-recipe")
    if (
        not isinstance(recipe, str)
        or not recipe
        or Path(recipe).is_absolute()
        or not (root / recipe).resolve().is_relative_to(root)
    ):
        raise ConfigurationError(
            "conda_recipe must be a path within the project"
        )
    account = cfg.get("anaconda_user", "ionbus" if ionbus else None)
    channels = ["conda-forge", "ionbus"] if ionbus else ["conda-forge"]
    branch = cfg.get("branch", "main")
    if not isinstance(branch, str) or not all(
        _NAME.fullmatch(part) for part in branch.split("/")
    ):
        raise ConfigurationError("Invalid branch")
    return Config(
        root,
        name,
        module,
        _policy(cfg.get("version", {})),
        Path(recipe),
        _names(cfg.get("conda_channels", channels), "conda_channels"),
        _name(account, "anaconda_user") if account is not None else None,
        _names(cfg.get("conda_outputs", [name]), "conda_outputs"),
        _name(cfg.get("remote", "origin"), "remote"),
        branch,
    )
