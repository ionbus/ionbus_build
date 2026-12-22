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
from .checkout import inspect_inputs
from .config import (
    BACKEND,
    BACKEND_MINIMUM,
    ConfigurationError,
    _name,
    load_config,
)
from .dependencies import REQ, entries, sources
from .layout import package_root
from .recipe_check import PYTHON_RANGE, plan_recipe
from .setup_plan import Plan, read, safe_path

TOML = "pyproject.toml"
GUIDE = (
    "https://github.com/ionbus/ionbus_build/blob/main/"
    "README_SETUP.md#3-build-and-verify"
)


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


def layout(plan: Plan) -> tuple[str | None, str]:
    base = package_root(plan.root)
    if base is None:
        plan.add("__init__.py", templates.INIT)
        return None, templates.INIT
    path = (base / "__init__.py").as_posix()
    plan.keep.append(path)
    return base.name or None, read(plan.root, path) or ""


def dependencies(
    plan: Plan, data: dict[str, Any], new: bool, requested: bool | None
) -> tuple[bool, list[tuple[str, str, str]]]:
    project = table(data, "project")
    dynamic = strings(project.get("dynamic", []), "project.dynamic")
    if "dependencies" in project and "dependencies" in dynamic:
        raise ConfigurationError(
            "Choose inline or dynamic dependencies, not both"
        )
    dynamic_table = table(table(table(data, "tool"), "setuptools"), "dynamic")
    table(dynamic_table, "dependencies")
    files, inline = sources(data)
    if not new and requested is False and files:
        raise ConfigurationError(
            "Existing metadata already uses a requirements file"
        )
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
    if new and (
        requested is True
        or (requested is None and read(plan.root, REQ) is not None)
    ):
        files = [REQ]
    available = []
    for name in files:
        if read(plan.root, name) is None:
            if name == REQ:
                plan.add(name, templates.REQUIREMENTS)
            else:
                plan.review.append(f"{name}: missing dependency file")
        else:
            available.append(name)
            plan.keep.append(name)
            if new:
                plan.notes.append(
                    f"Confirm {name} contains runtime dependencies only"
                )
    deps = entries(plan.root, available, inline)
    for label, value, _ in deps:
        if not value:
            continue
        if not re.match(r"^[a-zA-Z0-9][\w.-]*(?:$|[\s;[<>=!~@])", value):
            message = f"{label} expected a requirement, got option or path"
            if new:
                raise ConfigurationError(message)
            plan.review.append(message)
        if "@" in value:
            plan.review.append(f"{label} PyPI rejects direct references")
        if "==" in value.split(";")[0]:
            plan.review.append(f"{label} confirm exact runtime pin")
        if re.match(
            r"^(pytest|twine|black|ruff|conda-build)\b", value, re.IGNORECASE
        ):
            plan.review.append(
                f"{label} confirm this is a runtime dependency"
            )
    return bool(files), deps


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
            "setup.py: import get_version from ionbus_build.version "
            "and pass version=get_version() to setup()"
        )
    if version_file != "_version.py" and version_file not in setup:
        plan.review.append(
            f'setup.py: pass version_file="{version_file}" to get_version()'
        )


def backend_floor(requirement: str) -> bool:
    name = re.match(r"ionbus[-_]build\b", requirement, re.IGNORECASE)
    if not name:
        return False
    minimum = tuple(map(int, BACKEND_MINIMUM.split(".")))
    spec = requirement[name.end() :].partition(";")[0]
    for bound in spec.split(","):
        match = re.fullmatch(r"\s*(?:>=?|~=|==)\s*(\d+(?:\.\d+)*)\s*", bound)
        if match:
            parts = tuple(map(int, match[1].split(".")))
            if parts + (0,) * (len(minimum) - len(parts)) >= minimum:
                return True
    return False


def check_metadata(plan: Plan, data: dict[str, Any], bootstrap: bool) -> None:
    project = table(data, "project")
    system = table(data, "build-system")
    backend = system.get("build-backend", "setuptools.build_meta")
    if backend not in (
        BACKEND,
        "setuptools.build_meta",
        "setuptools.build_meta:__legacy__",
    ):
        raise ConfigurationError(
            f"Unsupported backend {backend}. Configure its version "
            "hook manually."
        )
    requires = strings(system.get("requires", []), "build-system.requires")
    build = {
        re.split(r"[\s<>=!~;\[]", item)[0].lower().replace("_", "-")
        for item in requires
    }
    if (
        (backend == BACKEND and "wheel" not in build)
        or "setuptools" not in build
        or ("ionbus-build" not in build and not bootstrap)
    ):
        plan.review.append(
            f"{TOML}: include setuptools, wheel and ionbus-build in "
            "[build-system].requires"
        )
    # Keep check usable without packaging. Flag unrecognized bounds for review.
    if (
        backend == BACKEND
        and "ionbus-build" in build
        and not any(backend_floor(item) for item in requires)
    ):
        plan.review.append(
            f"{TOML}: confirm build requirements enforce "
            f"ionbus-build>={BACKEND_MINIMUM},<2"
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
            f'{TOML}: remove any fixed version and add "version" to '
            "[project].dynamic"
        )
    readme = project.get("readme")
    if isinstance(readme, dict):
        readme = readme.get("file")
    if isinstance(readme, str) and read(plan.root, readme) is None:
        plan.review.append(f"{TOML}: missing README {readme}")
    elif isinstance(readme, str):
        plan.keep.append(readme)
    for pattern in strings(
        project.get("license-files", []), "project.license-files"
    ):
        safe_path(plan.root, pattern)
        matches = [p for p in plan.root.glob(pattern) if p.is_file()]
        if not matches:
            plan.review.append(f"{TOML}: missing license {pattern}")
        for path in matches:
            relative = path.relative_to(plan.root).as_posix()
            safe_path(plan.root, relative)
            if relative not in plan.keep:
                plan.keep.append(relative)
    license_spec = project.get("license")
    if isinstance(license_spec, dict) and isinstance(
        license_spec.get("file"), str
    ):
        name = license_spec["file"]
        if read(plan.root, name) is None:
            plan.review.append(f"{TOML}: missing license {name}")
        else:
            plan.keep.append(name)


def check_git(plan: Plan, prefix: str) -> None:
    root = plan.root
    try:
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


def version_source(root: Path, version_file: str, init: str) -> str:
    """Inspect one relative re-export of __version__ without importing it."""
    try:
        tree = ast.parse(init)
    except SyntaxError:
        # The project may use newer Python syntax than the build host.
        return init
    for node in ast.walk(tree):
        if not isinstance(node, ast.ImportFrom) or node.level != 1:
            continue
        if not node.module or node.module == "_version":
            continue
        if any(
            (item.asname or item.name) == "__version__" for item in node.names
        ):
            folder = Path(version_file).parent
            helper = folder.joinpath(*node.module.split("."))
            source = read(root, helper.with_suffix(".py").as_posix())
            if source is None:
                source = read(root, (helper / "__init__.py").as_posix())
            if source is not None:
                return source
    return init


def plan_project(root: Path, args: argparse.Namespace) -> Plan:
    if sys.version_info < (3, 11):
        raise ConfigurationError("Setup requires Python 3.11+")
    import tomllib

    if (
        not (root / ".git").exists()
        or Path(_git(root, "rev-parse", "--show-toplevel")).resolve() != root
    ):
        raise ConfigurationError("Run from the Git repository root")
    plan = Plan(root)
    for path in ("MANIFEST.in", "setup.cfg", "LICENSE"):
        if read(root, path) is not None:
            plan.keep.append(path)
    if "MANIFEST.in" in plan.keep:
        plan.review.append(
            "MANIFEST.in can change the source archive independently of "
            "pyproject.toml. Compare the archive and wheel with --files "
            "before removing any rules."
        )
    if (root / "setup.cfg").exists():
        plan.notes.append(
            "Check existing setup.cfg for conflicting setuptools settings."
        )
    raw = read(root, TOML)
    data = tomllib.loads(raw) if raw is not None else {}
    project = table(data, "project")
    settings = table(table(data, "tool"), "ionbus-build")
    src, init = layout(plan)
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
            "Distribution name inferred from the directory. Confirm "
            "before creating files."
        )
    if not src and root.name != module:
        plan.review.append(
            f"Rename repository directory to {module} for submodule imports"
        )
    if read(root, version_file) is None and args.command == "init":
        plan.add(version_file, templates.VERSION)
    source = version_source(root, version_file, init)
    if "_version" in source and not re.search(
        r"(ImportError|ModuleNotFoundError|try_import|suppress\()", source
    ):
        plan.notes.append(
            "Could not confirm __init__.py handles a missing "
            "_version.py in an unbuilt checkout."
        )
    elif "__version__" not in init:
        plan.notes.append(
            "Optional: expose __version__ with an unbuilt checkout "
            "fallback in __init__.py."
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
            f"{TOML}: set project.requires-python to the supported "
            "runtime range"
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
    external = safe_path(root, recipe_file).exists()
    conda = (
        args.conda
        or external
        or "conda" in settings
        or "conda_recipe" in settings
    )
    config = load_config(root) if raw is not None and existing_name else None
    use_backend = (
        setup is None and not bootstrap and "setup.cfg" not in plan.keep
        if raw is None
        else table(data, "build-system").get("build-backend") == BACKEND
    )
    uses_file, deps = dependencies(
        plan, data, raw is None, args.requirements_file
    )
    if raw is None:
        if not python:
            plan.review.append(
                "Missing pyproject.toml. Supply --requires-python "
                '">=3.9" with your actual runtime minimum.'
            )
            if args.command == "init":
                raise ConfigurationError(plan.review[-1])
        else:
            readme = next(
                (
                    p
                    for p in ("README_PIP.md", "README.md")
                    if read(root, p) is not None
                ),
                None,
            )
            if readme:
                plan.keep.append(readme)
            plan.add(
                TOML,
                templates.metadata(
                    name,
                    module,
                    python,
                    uses_file,
                    conda and not external,
                    readme,
                    use_backend,
                ),
            )
    else:
        plan.keep.append(TOML)
        if not existing_name:
            plan.review.append(f'{TOML}: set [project].name = "{name}"')
        if use_backend and setup is not None:
            raise ConfigurationError(
                "Remove setup.py or keep setuptools.build_meta"
            )
        if config and config.import_name != module:
            plan.review.append(
                f'{TOML}: set [tool.ionbus-build].import_name = "{module}"'
            )
        check_metadata(plan, data, bootstrap)
        if args.diff and not bootstrap:
            from .setup_plan import suggest_metadata

            suggest_metadata(plan, raw, data, conda and not external)
    if use_backend:
        plan.notes.append(
            "ionbus_build.backend manages version and package files without setup.py"
        )
    elif setup is None:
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
    if conda:
        if config and config.generated is not None:
            from .recipes import generate

            try:
                model = generate(config)
                plan.notes.extend(model.notes)
                plan.keep.extend(
                    path.relative_to(root).as_posix()
                    for path in model.files.values()
                )
            except ConfigurationError as exc:
                plan.review.append(str(exc))
        else:
            if raw is not None and not external:
                plan.review.append(
                    "Add [tool.ionbus-build.conda] for a generated recipe or supply the configured recipe"
                )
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
            and "conda_channels" not in settings
            and (not config or "ionbus" not in config.channels)
        ):
            plan.review.append(
                f"{TOML}: check dependency channels, e.g. "
                '[tool.ionbus-build] conda_channels = ["conda-forge", "ionbus"]'
            )
        if not config or not config.account:
            plan.notes.append(
                "Conda publishing only: set anaconda_user to your "
                "own account before uploading."
            )
    if (
        conda
        and config
        and name != name.lower()
        and config.outputs == (name,)
    ):
        plan.review.append(
            f'{TOML}: set conda_outputs = ["{name.lower()}"] for '
            "lowercase Conda filenames"
        )
    inspect_inputs(
        plan,
        module,
        bool(src),
        version_file,
        settings,
        use_backend
        or "package_options(" in (setup or plan.files.get("setup.py", "")),
        args.files,
        args.command == "check",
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
