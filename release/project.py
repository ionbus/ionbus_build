"""Read-only project analysis and exclusive creation of missing files."""

from __future__ import annotations

import argparse
import ast
import keyword
import re
import sys
from pathlib import Path
from typing import Any

from ..tags import (
    GitCommandError,
    IonBusBuildError,
    NoPreviousTagError,
    _git,
    _previous_tag,
)
from . import templates
from .config import ConfigurationError, _name, load_config
from .recipe_check import PYTHON_RANGE, plan_recipe
from .setup_plan import Plan, read, safe_path

TOML = "pyproject.toml"
REQ = "requirements.txt"
GUIDE = "https://github.com/ionbus/ionbus_build#3-build-and-verify"


def table(data: dict[str, Any], key: str) -> dict[str, Any]:
    value = data.get(key, {})
    if not isinstance(value, dict):
        raise ConfigurationError(f"Expected table {key} in {TOML}")
    return value


def strings(value: Any, label: str) -> list[str]:
    if not isinstance(value, list) or not all(
        isinstance(v, str) for v in value
    ):
        raise ConfigurationError(f"Expected a list of strings for {label}")
    return value


def layout(root: Path) -> tuple[str | None, str]:
    flat = read(root, "__init__.py")
    src = safe_path(root, "src")
    packages = (
        [
            p
            for p in src.iterdir()
            if p.is_dir() and (p / "__init__.py").is_file()
        ]
        if src.is_dir()
        else []
    )
    if flat is not None and not packages:
        return None, flat
    if flat is None and len(packages) == 1:
        module = packages[0].name
        return module, read(root, f"src/{module}/__init__.py") or ""
    raise ConfigurationError(
        "Expected __init__.py at the root or one src/<package>/__init__.py. Review package discovery manually."
    )


def dependencies(
    plan: Plan, data: dict[str, Any], new: bool, requested: bool
) -> tuple[bool, list[str]]:
    project = table(data, "project")
    dynamic = strings(project.get("dynamic", []), "project.dynamic")
    inline = strings(project.get("dependencies", []), "project.dependencies")
    if "dependencies" in project and "dependencies" in dynamic:
        raise ConfigurationError(
            "Choose inline or dynamic dependencies, not both"
        )
    dynamic_table = table(table(table(data, "tool"), "setuptools"), "dynamic")
    file_spec = table(dynamic_table, "dependencies").get("file")
    if isinstance(file_spec, str):
        file_spec = [file_spec]
    files = strings(file_spec or [], "dependencies.file")
    if files and "dependencies" not in dynamic:
        plan.review.append(
            f"{TOML}: declare dependencies dynamic or remove the file setting"
        )
    if "dependencies" in dynamic and not files:
        plan.review.append(
            f"{TOML}: check the source of dynamic dependencies"
        )
    if requested and not new and REQ not in files:
        raise ConfigurationError(
            f"{TOML}: configure dynamic dependencies from {REQ} first"
        )
    if new and (requested or safe_path(plan.root, REQ).exists()):
        files = [REQ]
    deps = list(inline)
    for name in files:
        existing = read(plan.root, name)
        if existing is None:
            if requested and name == REQ:
                plan.add(name, templates.REQUIREMENTS)
            else:
                plan.review.append(
                    f"{name}: missing dependency file referenced by {TOML}"
                )
            continue
        plan.keep.append(name)
        for number, line in enumerate(existing.splitlines(), 1):
            value = line.split("#", 1)[0].strip()
            if not value:
                continue
            if not re.match(r"^[a-zA-Z0-9][\w.-]*(?:$|[\s;[<>=!~@])", value):
                message = f"{name}:{number} use a package requirement instead of a pip option or path"
                if new:
                    raise ConfigurationError(message)
                plan.review.append(message)
            elif re.match(
                r"^(pytest|twine|black|ruff|conda-build)\b",
                value,
                re.IGNORECASE,
            ):
                plan.review.append(
                    f"{name}:{number} confirm this is a runtime dependency"
                )
            deps.append(value)
    names = []
    for dep in deps:
        match = re.match(r"[A-Za-z0-9][A-Za-z0-9._-]*", dep)
        if match:
            names.append(match[0])
        else:
            plan.review.append(f"{TOML}: check dependency syntax")
    return bool(files), names


def check_setup(plan: Plan, setup: str, version_file: str) -> None:
    try:
        tree = ast.parse(setup)
    except SyntaxError as exc:
        raise ConfigurationError(f"setup.py:{exc.lineno} {exc.msg}") from exc
    calls = [node for node in ast.walk(tree) if isinstance(node, ast.Call)]
    if not any(
        any(
            kw.arg == "version"
            and isinstance(kw.value, ast.Call)
            and ast.unparse(kw.value.func).split(".")[-1] == "get_version"
            for kw in node.keywords
        )
        for node in calls
        if ast.unparse(node.func).split(".")[-1] == "setup"
    ):
        plan.review.append(
            "setup.py: import get_version from ionbus_build.version and pass version=get_version() to setup()"
        )
    if version_file != "_version.py" and version_file not in setup:
        plan.review.append(
            f'setup.py: pass version_file="{version_file}" to get_version()'
        )


def check_metadata(plan: Plan, data: dict[str, Any], bootstrap: bool) -> None:
    project = table(data, "project")
    system = table(data, "build-system")
    backend = system.get("build-backend", "setuptools.build_meta")
    if backend not in (
        "setuptools.build_meta",
        "setuptools.build_meta:__legacy__",
    ):
        raise ConfigurationError(
            f"Unsupported backend {backend}. Configure its version hook manually."
        )
    requires = strings(system.get("requires", []), "build-system.requires")
    build = {
        re.split(r"[\s<>=!~;\[]", item)[0].lower().replace("_", "-")
        for item in requires
    }
    if "setuptools" not in build or (
        "ionbus-build" not in build and not bootstrap
    ):
        plan.review.append(
            f"{TOML}: include setuptools, wheel and ionbus-build in [build-system].requires"
        )
    tool = table(data, "tool")
    if any(
        item in tool
        for item in ("setuptools_scm", "setuptools-git-versioning")
    ):
        plan.review.append(
            f"{TOML}: remove competing version providers before building"
        )
    if "version" in project or "version" not in project.get("dynamic", []):
        plan.review.append(
            f'{TOML}: remove any fixed version and add "version" to [project].dynamic'
        )
    readme = project.get("readme")
    if isinstance(readme, dict):
        readme = readme.get("file")
    if isinstance(readme, str) and read(plan.root, readme) is None:
        plan.review.append(f"{TOML}: missing README {readme}")


def check_ignore(plan: Plan, version_file: str) -> None:
    name = ".gitignore"
    current = read(plan.root, name)
    template = templates.ignores(version_file)
    if current is None:
        plan.add(name, template)
        return
    plan.keep.append(name)
    lines = {line.strip().strip("/") for line in current.splitlines()}
    missing = [
        line
        for line in template.splitlines()
        if line and not line.startswith("#") and line.strip("/") not in lines
    ]
    if missing:
        plan.review.append(f"{name}: add {' '.join(missing)}")
        plan.patches[name] = (
            current,
            current.rstrip("\n") + "\n" + "\n".join(missing) + "\n",
        )


def check_git(plan: Plan, prefix: str) -> None:
    root = plan.root
    if not (root / ".git").exists():
        plan.notes.append(
            "No Git repository here. Initialize one before releasing."
        )
        return
    try:
        if not _git(root, "ls-files", "--", ".gitignore") or _git(
            root,
            "--no-optional-locks",
            "status",
            "--porcelain",
            "--",
            ".gitignore",
        ):
            plan.notes.append("Ignore rules are not committed.")
        if not _git(root, "rev-list", "-1", "--all"):
            plan.notes.append(
                "No Git commits yet. See the first-build override."
            )
        else:
            plan.notes.append(
                "Reachable version: " + _previous_tag(root, prefix)
            )
    except NoPreviousTagError:
        plan.notes.append(
            "No reachable version tag. See the first-build override."
        )
    except GitCommandError as exc:
        plan.notes.append(f"Git check unavailable: {exc}")


def plan_project(root: Path, args: argparse.Namespace) -> Plan:
    if sys.version_info < (3, 11):
        raise ConfigurationError("Setup requires Python 3.11+")
    import tomllib

    plan = Plan(root)
    if (root / "setup.cfg").exists():
        plan.notes.append(
            "Check existing setup.cfg for conflicting setuptools settings."
        )
    raw = read(root, TOML)
    data = tomllib.loads(raw) if raw is not None else {}
    project = table(data, "project")
    settings = table(table(data, "tool"), "ionbus-build")
    src, init = layout(root)
    existing_name = project.get("name")
    if existing_name and args.name and args.name != existing_name:
        raise ConfigurationError("--name conflicts with project.name")
    name = _name(
        existing_name or args.name or (src or root.name).replace("_", "-"),
        "distribution name",
    )
    configured = settings.get("import_name")
    module = configured or args.import_name or src or name.replace("-", "_")
    if (
        not isinstance(module, str)
        or not module.isidentifier()
        or keyword.iskeyword(module)
    ):
        raise ConfigurationError("Specify a valid --import-name")
    if (src and module != src) or (
        args.import_name and args.import_name != module
    ):
        raise ConfigurationError(
            "--import-name conflicts with configuration or src directory"
        )
    version_file = f"src/{module}/_version.py" if src else "_version.py"
    plan.notes.append(
        f"Distribution {name}, import {module}, version file {version_file}"
    )
    if not existing_name and not args.name:
        plan.notes.append(
            "Distribution name inferred from the directory. Confirm before creating files."
        )
    safe_path(root, version_file)
    if "_version" in init and not re.search(
        r"(ImportError|ModuleNotFoundError|try_import|suppress\()", init
    ):
        plan.notes.append(
            "Check __init__.py handles a missing _version.py in an unbuilt checkout."
        )
    elif "__version__" not in init:
        plan.notes.append(
            "Optional: expose __version__ with an unbuilt checkout fallback in __init__.py."
        )
    minimum = project.get("requires-python")
    if args.requires_python and minimum and args.requires_python != minimum:
        raise ConfigurationError(
            "--requires-python conflicts with project.requires-python"
        )
    if minimum is not None and not isinstance(minimum, str):
        raise ConfigurationError("project.requires-python must be a string")
    python = minimum or args.requires_python
    if not minimum and python and not PYTHON_RANGE.fullmatch(python):
        raise ConfigurationError(
            'Use --requires-python ">=3.9" or a range such as ">=3.9,<4"'
        )
    if not minimum and raw is not None:
        plan.review.append(
            f"{TOML}: set project.requires-python to the supported runtime range"
        )
    setup = read(root, "setup.py")
    bootstrap = (
        name == "ionbus-build"
        and (root / "version.py").is_file()
        and (root / "release/cli.py").is_file()
    )
    recipe = settings.get("conda_recipe", "conda-recipe")
    if not isinstance(recipe, str):
        raise ConfigurationError("Expected conda_recipe directory")
    recipe_file = (
        (safe_path(root, recipe) / "meta.yaml").relative_to(root).as_posix()
    )
    conda = args.conda or safe_path(root, recipe_file).exists()
    config = load_config(root) if raw is not None and existing_name else None
    uses_file, deps = dependencies(
        plan, data, raw is None, args.requirements_file
    )
    if raw is None:
        if not python:
            plan.review.append(
                'Missing pyproject.toml. Supply --requires-python ">=3.9" with your actual runtime minimum.'
            )
            if args.command == "init":
                raise ConfigurationError(plan.review[-1])
        else:
            plan.add(
                TOML,
                templates.metadata(name, module, python, uses_file, conda),
            )
    else:
        plan.keep.append(TOML)
        if not existing_name:
            plan.review.append(f'{TOML}: set [project].name = "{name}"')
        if config and config.import_name != module:
            plan.review.append(
                f'{TOML}: set [tool.ionbus-build].import_name = "{module}"'
            )
        check_metadata(plan, data, bootstrap)
        if args.diff and not bootstrap:
            from .setup_plan import suggest_metadata

            suggest_metadata(plan, raw, data, conda)
    if setup is None:
        if "version" in project or any(
            k in table(data, "tool")
            for k in ("setuptools_scm", "setuptools-git-versioning")
        ):
            plan.review.append(
                "Resolve competing version settings before generating setup.py"
            )
        else:
            plan.add("setup.py", templates.setup(module, bool(src)))
    else:
        plan.keep.append("setup.py")
        check_setup(plan, setup, version_file)
    check_ignore(plan, version_file)
    if conda:
        plan_recipe(
            plan,
            recipe_file,
            name,
            module,
            python,
            deps,
            setup or "",
            bootstrap,
        )
        if (
            raw is not None
            and not bootstrap
            and (not config or "ionbus" not in config.channels)
        ):
            plan.review.append(
                f'{TOML}: check dependency channels, e.g. [tool.ionbus-build] conda_channels = ["conda-forge", "ionbus"]'
            )
        if not config or not config.account:
            plan.notes.append(
                "Conda publishing only: set anaconda_user to your own account before uploading."
            )
    if (
        conda
        and config
        and name != name.lower()
        and config.outputs == (name,)
    ):
        plan.review.append(
            f'{TOML}: set conda_outputs = ["{name.lower()}"] for lowercase Conda filenames'
        )
    check_git(plan, config.policy.tag_prefix if config else "")
    return plan


def run_setup(root: Path, args: argparse.Namespace) -> int:
    """Return 0 for complete, 1 for outstanding work, 2 for invalid input."""
    try:
        plan = plan_project(root.resolve(), args)
        plan.report(args.diff)
        write = args.command == "init" and not (args.dry_run or args.diff)
        if write:
            plan.write()
        incomplete = bool(plan.review or (plan.files and not write))
        print(
            "Action needed." if incomplete else "Setup checks passed.",
            f"Verify: {GUIDE}",
        )
        return int(incomplete)
    except (OSError, ValueError, IonBusBuildError) as exc:
        print(f"BLOCKED: {exc}", file=sys.stderr)
        return 2
