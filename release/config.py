"""Read project metadata and validate build and release settings."""

from __future__ import annotations

import keyword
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

BACKEND = "ionbus_build.backend"
BACKEND_MINIMUM = "1.1.0.0"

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
    generated: dict[str, Any] | None
    mappings: dict[str, str | bool]
    use_backend: bool = False

    @property
    def has_conda(self) -> bool:
        return (
            self.generated is not None
            or (self.root / self.recipe / "meta.yaml").is_file()
        )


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


def _generated_sdist_config(root: Path, path: Path) -> bool:
    """Allow only the inert egg-info settings setuptools writes into sdists."""
    from ..version import _archive_version

    git = root / ".git"
    if (
        git.exists()
        or git.is_symlink()
        or path.is_symlink()
        or not path.is_file()
        or (root / "PKG-INFO").is_symlink()
        or not _archive_version(root)
    ):
        return False
    # Match only setuptools' two generated defaults. Even an egg_info
    # section can otherwise change the version through tag_build.
    return bool(
        re.fullmatch(
            rb"\s*\[egg_info\]\s+tag_build[ \t]*=[ \t]*\r?\n"
            rb"\s*tag_date[ \t]*=[ \t]*0\s*",
            path.read_bytes(),
        )
    )


def validate_backend_files(root: Path) -> None:
    """Reject other packaging inputs before setup planning or delegation."""
    for name in ("setup.py", "MANIFEST.in", "setup.cfg"):
        path = root / name
        if not path.exists() and not path.is_symlink():
            continue
        if name == "setup.cfg" and _generated_sdist_config(root, path):
            continue
        raise ConfigurationError(
            f"{BACKEND} conflicts with {name}. Keep setuptools.build_meta "
            f"or move the settings into pyproject.toml and remove {name}."
        )


def _validate_backend(root: Path, project: dict, tool: dict) -> None:
    """Reject competing build inputs before invoking setuptools."""
    validate_backend_files(root)
    dynamic = project.get("dynamic", [])
    if (
        "version" in project
        or not isinstance(dynamic, list)
        or "version" not in dynamic
    ):
        raise ConfigurationError(
            "ionbus_build.backend requires a dynamic project version"
        )
    st = tool.get("setuptools", {})
    if not isinstance(st, dict):
        raise ConfigurationError("Expected [tool.setuptools] table")
    providers = st.get("dynamic", {})
    if (
        not isinstance(providers, dict)
        or "version" in providers
        or "setuptools_scm" in tool
        or "setuptools-git-versioning" in tool
    ):
        raise ConfigurationError("Remove competing version providers")
    conflicts = {
        "packages",
        "package-dir",
        "py-modules",
        "package-data",
        "include-package-data",
        "data-files",
        "script-files",
    } & {key.replace("_", "-") for key in st}
    if conflicts:
        raise ConfigurationError(
            f"{BACKEND} conflicts with [tool.setuptools] "
            f"{', '.join(sorted(conflicts))}. "
            "Use [tool.ionbus-build] for file selection or keep "
            "setuptools.build_meta for custom package discovery."
        )


def load_config(root: Path, *, compare: bool = False) -> Config:
    """Load one project. The upload account must be set explicitly."""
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
    system = data.get("build-system", {})
    if not isinstance(system, dict):
        raise ConfigurationError("Expected [build-system] table")
    use_backend = system.get("build-backend") == BACKEND
    tool = data.get("tool", {})
    if not isinstance(tool, dict):
        raise ConfigurationError("Expected a [tool] table")
    from .files import KEYS, rules

    if use_backend:
        _validate_backend(root, project, tool)
    cfg = _table(
        tool.get("ionbus-build", {}),
        "ionbus-build",
        {
            *KEYS,
            "version",
            "import_name",
            "conda_recipe",
            "conda",
            "conda_names",
            "conda_channels",
            "anaconda_user",
            "conda_outputs",
            "remote",
            "branch",
        },
    )
    rules(cfg)
    module = cfg.get("import_name", name.replace("-", "_"))
    if not isinstance(module, str) or not all(
        x.isidentifier() for x in module.split(".")
    ):
        raise ConfigurationError("Invalid import_name")
    if use_backend and (
        not module.isidentifier() or keyword.iskeyword(module)
    ):
        raise ConfigurationError("Expected a single Python import name")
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
    account = cfg.get("anaconda_user")
    channels = cfg.get("conda_channels", ["conda-forge"])
    branch = cfg.get("branch", "main")
    if not isinstance(branch, str) or not all(
        _NAME.fullmatch(part) for part in branch.split("/")
    ):
        raise ConfigurationError("Invalid branch")
    from .dependencies import mappings

    generated = cfg.get("conda")
    outputs = _names(cfg.get("conda_outputs", [name]), "conda_outputs")
    if "conda" in cfg:
        from .recipes import output_names

        if not compare and (
            "conda_recipe" in cfg
            or "conda_outputs" in cfg
            or (root / recipe / "meta.yaml").exists()
        ):
            raise ConfigurationError(
                "Generated Conda settings conflict with an external recipe "
                "or conda_outputs. Review with show-recipe --compare."
            )
        outputs = output_names(name, cfg["conda"])
    return Config(
        root,
        name,
        module,
        _policy(cfg.get("version", {})),
        Path(recipe),
        _names(channels, "conda_channels"),
        _name(account, "anaconda_user") if account is not None else None,
        outputs,
        _name(cfg.get("remote", "origin"), "remote"),
        branch,
        generated,
        mappings(cfg.get("conda_names", {})),
        use_backend,
    )
