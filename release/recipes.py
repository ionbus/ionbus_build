"""Plan portable Conda recipes without importing or executing project code."""

from __future__ import annotations

import hashlib
import json
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .. import __version__
from .config import Config, ConfigurationError, _name, _table
from .dependencies import conda_spec, constraints, expand_extra, runtime
from .setup_plan import safe_path

_TEST = {
    "test_files",
    "test_source_files",
    "test_commands",
    "test_imports",
    "test_platforms",
}
_SHARED = _TEST | {"conda_only", "summary"}
_BASE = _SHARED | {
    "outputs",
    "source",
    "build_number",
    "check_version",
    "description",
    "license_family",
}
_OUTPUT = _SHARED | {
    "name",
    "extras",
    "extends",
    "include_build_tools",
    "requires_python",
}


def strings(cfg: dict, key: str, default: tuple[str, ...] = ()) -> list[str]:
    value = cfg.get(key, list(default))
    if not isinstance(value, list) or not all(
        isinstance(x, str) and x.strip() for x in value
    ):
        raise ConfigurationError(
            f"{key} must be an array of nonempty strings"
        )
    return value


def output_names(name: str, base: dict) -> tuple[str, ...]:
    _table(base, "conda", _BASE)
    if base.get("source", "checkout") not in ("checkout", "sdist"):
        raise ConfigurationError("Conda source must be checkout or sdist")
    number = base.get("build_number", 0)
    if type(number) is not int or number < 0:
        raise ConfigurationError("Invalid Conda build_number")
    outputs = base.get("outputs", [])
    if not isinstance(outputs, list):
        raise ConfigurationError("conda.outputs must be an array of tables")
    names = [name.lower()]
    for item in outputs:
        _table(item, "conda.outputs", _OUTPUT)
        n = _name(item.get("name"), "output name")
        if n != n.lower() or n in names:
            raise ConfigurationError(
                f"Duplicate or non-lowercase output: {n}"
            )
        names.append(n)
    for cfg in [base, *outputs]:
        for key in cfg:
            if key in ("include_build_tools", "check_version"):
                if not isinstance(cfg[key], bool):
                    raise ConfigurationError(f"{key} must be a boolean")
            elif key in _TEST | {"conda_only", "extends", "extras"}:
                strings(cfg, key)
            elif key not in ("outputs", "build_number") and not isinstance(
                cfg[key], str
            ):
                raise ConfigurationError(f"{key} must be a string")
    return tuple(names)


def _quote(value: str) -> str:
    if not isinstance(value, str):
        raise ConfigurationError(f"Expected recipe text, got {value!r}")
    if any(token in value for token in ("{{", "{%", "{#", "\x00")):
        raise ConfigurationError("Jinja syntax or NUL in recipe input")
    return json.dumps(value, ensure_ascii=False)


class _Pin(str):
    """Only generated sibling pins may contain template syntax."""


def _yaml(obj: dict, indent: str = "") -> list[str]:
    """Emit block mappings and lists, quoting every user-supplied scalar."""
    lines = []
    for key, value in obj.items():
        if not value and value != 0:
            continue
        if isinstance(value, (dict, list)):
            lines.append(f"{indent}{key}:")
            if isinstance(value, dict):
                lines.extend(_yaml(value, indent + "  "))
            else:
                for item in value:
                    if isinstance(item, dict):
                        nested = _yaml(item, indent + "    ")
                        nested[0] = indent + "  - " + nested[0].lstrip()
                        lines.extend(nested)
                    else:
                        text = (
                            item if isinstance(item, _Pin) else _quote(item)
                        )
                        lines.append(f"{indent}  - {text}")
        elif isinstance(value, int):
            lines.append(f"{indent}{key}: {value}")
        else:
            lines.append(f"{indent}{key}: {_quote(value)}")
    return lines


def _merge(specs: list[str], inherited: tuple[str, ...] = ()) -> list[str]:
    """Keep child constraints only when they narrow a sibling's requirements."""
    from packaging.specifiers import SpecifierSet

    seen: dict[str, str] = {}
    added: dict[str, str] = {}
    for i, spec in enumerate([*inherited, *specs]):
        name, _, constraint = spec.partition(" ")
        old = seen.get(name)
        if old is not None and (old == constraint or not constraint):
            continue
        try:
            combined = SpecifierSet(",".join(filter(None, [old, constraint])))
            if getattr(combined, "is_unsatisfiable", lambda: False)():
                raise ConfigurationError(
                    f"Conflicting constraints for {name}: {combined}"
                )
            if old and constraint:
                prior = SpecifierSet(old)
                if combined == prior or getattr(
                    prior, "is_subset", lambda x: False
                )(combined):
                    continue
                if not hasattr(combined, "is_unsatisfiable"):
                    raise ConfigurationError(
                        f"Upgrade packaging to check overlapping requirements for {name}"
                    )
                if not SpecifierSet(constraint).is_subset(prior):
                    constraint = str(combined)
        except ValueError as exc:
            raise ConfigurationError(
                f"Invalid requirements for {name}: {exc}"
            ) from exc
        seen[name] = constraint
        if i >= len(inherited):
            added[name] = (name + " " + constraint).rstrip()
    return list(added.values())


@dataclass
class Recipe:
    text: str
    files: dict[str, Path]
    notes: list[str]

    def stage(self, path: Path) -> None:
        path.mkdir()
        for name, source in self.files.items():
            shutil.copyfile(source, path / name)
        (path / "meta.yaml").write_text(self.text, encoding="utf-8")


def generate(
    config: Config,
    version: str = "VERSION_PLACEHOLDER",
    *,
    archive: Path | None = None,
    preview: bool = True,
) -> Recipe:
    if sys.version_info < (3, 11):
        raise ConfigurationError("Generating recipes requires Python 3.11+")
    import tomllib

    from .recipe_check import PYTHON_RANGE, compiled

    base = config.generated
    if base is None:
        raise ConfigurationError(
            "Enable generation with [tool.ionbus-build.conda]"
        )
    root = config.root
    data = tomllib.loads(
        (root / "pyproject.toml").read_text(encoding="utf-8")
    )
    project = data["project"]
    setup = root / "setup.py"
    if compiled(
        root, setup.read_text(encoding="utf-8") if setup.is_file() else ""
    ):
        raise ConfigurationError(
            "Native sources require a platform-specific recipe"
        )
    python = project.get("requires-python", "")
    if not isinstance(python, str) or not PYTHON_RANGE.fullmatch(python):
        raise ConfigurationError(
            "Set project.requires-python to a supported range"
        )
    python = python.replace(" ", "")
    name = config.outputs[0]
    notes: list[str] = []
    files: dict[str, Path] = {}

    def translate(
        values: list[str], group: str, *, literal: bool = False
    ) -> list[str]:
        result = []
        for dep in values:
            value, alias = ("", dep) if literal else (dep, "")
            spec = conda_spec(
                group,
                value,
                alias,
                local=config.mappings,
                notes=notes,
                python=python,
            )
            if spec:
                result.append(spec)
        return result

    host = _merge(
        [
            "python >=3.11",
            "pip",
            *translate(
                strings(data.get("build-system", {}), "requires"),
                "build-system.requires",
            ),
        ]
    )
    if not any(s.split()[0] == "setuptools" for s in host):
        raise ConfigurationError(
            "Generated recipes require setuptools in build-system.requires"
        )
    run = _merge(
        [
            "python " + python,
            *runtime(root, notes),
            *translate(
                strings(base, "conda_only"), "conda_only", literal=True
            ),
        ]
    )
    source = {"path": "<checkout>" if preview else root.as_posix()}
    if base.get("source") == "sdist":
        if archive is None:
            if not preview:
                raise ConfigurationError(
                    "Build Python artifacts before the sdist recipe"
                )
            source = {"url": "<verified-sdist>", "sha256": "<sha256>"}
        else:
            with archive.open("rb") as f:
                digest = hashlib.file_digest(f, "sha256").hexdigest()
            source = {"url": archive.as_uri(), "sha256": digest}

    def tests(cfg: dict, primary: bool = False) -> dict:
        imports = strings(
            cfg, "test_imports", (config.import_name,) if primary else ()
        )
        commands = strings(cfg, "test_commands").copy()
        if primary and base.get("check_version", False):
            commands.append(
                f"""python -c "import {config.import_name} as m; assert m.__version__ == '{version}'" """.strip()
            )
        test = {"imports": imports, "commands": commands}
        if commands or "test_files" in cfg and not primary:
            for rel in strings(
                cfg, "test_files", tuple(strings(base, "test_files"))
            ):
                path = safe_path(root, rel)
                if (
                    not path.is_file()
                    or path.name in {"meta.yaml", "conda_build_config.yaml"}
                    or files.setdefault(path.name, path) != path
                ):
                    raise ConfigurationError(
                        f"Invalid or colliding test file {rel}"
                    )
                test.setdefault("files", []).append(path.name)
        for pattern in strings(cfg, "test_source_files"):
            safe_path(root, pattern)
            matches = [p for p in root.glob(pattern) if p.is_file()]
            if not matches:
                raise ConfigurationError(
                    f"No test source files match {pattern}"
                )
            for p in matches:
                safe_path(root, p.relative_to(root).as_posix())
            test.setdefault("source_files", []).append(pattern)
        return {k: v for k, v in test.items() if v}

    urls = project.get("urls", {})
    if not isinstance(urls, dict):
        raise ConfigurationError("Invalid project.urls")
    urls = {k.lower(): v for k, v in urls.items()}
    license = project.get("license")
    if isinstance(license, dict):
        license = license.get("text")
    about = {
        "summary": base.get("summary", project.get("description", name)),
        "description": base.get("description"),
        "home": urls.get("homepage") or urls.get("repository"),
        "dev_url": urls.get("repository"),
        "doc_url": urls.get("documentation"),
        "license": license,
        "license_family": base.get(
            "license_family", "MIT" if license == "MIT" else None
        ),
        "license_file": strings(project, "license-files"),
    }
    build: dict[str, Any] = {
        "number": base.get("build_number", 0),
        "noarch": "python",
        "script": "python -m pip install . --no-deps --no-build-isolation",
    }
    scripts = project.get("scripts", {})
    if not isinstance(scripts, dict):
        raise ConfigurationError("Invalid project.scripts")
    if scripts:
        build["entry_points"] = [f"{k} = {v}" for k, v in scripts.items()]
    result: dict[str, Any] = {
        "package": {"name": name, "version": version},
        "source": source,
        "build": build,
        "requirements": {"host": host, "run": run},
        "test": tests(base, True),
    }
    pending = {item["name"]: item for item in base.get("outputs", [])}
    provided = {name: run}
    outputs: list[dict] = [{"name": name}]

    def add(n: str, trail: tuple[str, ...] = ()) -> None:
        if n in provided:
            return
        if n not in pending or n in trail:
            raise ConfigurationError(f"Unknown or cyclic Conda parent: {n}")
        cfg = pending[n]
        parents = strings(cfg, "extends", (name,))
        if not parents or len(set(parents)) != len(parents):
            raise ConfigurationError(f"Invalid extends for {n}")
        inherited = []
        for parent in parents:
            add(parent, (*trail, n))
            inherited.extend(provided[parent])
        deps = translate(
            strings(cfg, "conda_only"), n + " conda_only", literal=True
        )
        if "requires_python" in cfg:
            deps.append("python " + constraints(n, cfg["requires_python"]))
        if cfg.get("include_build_tools"):
            deps.extend(s for s in host if s.split()[0] != "python")
        for extra in strings(cfg, "extras"):
            deps.extend(
                translate(expand_extra(project, extra), f"{n} extra {extra}")
            )
        remaining = _merge(deps, tuple(inherited))
        provided[n] = _merge(inherited + remaining)
        pins = [
            _Pin("{{ pin_subpackage('" + p + "', exact=True) }}")
            for p in parents
        ]
        outputs.append(
            {
                "name": n,
                "build": {"noarch": "generic"},
                "requirements": {"run": [*pins, *remaining]},
                "test": tests(cfg),
                "about": {"summary": cfg.get("summary", n)},
            }
        )

    for child in pending:
        add(child)
    if pending:
        result["outputs"] = outputs
    result["about"] = about
    lines = [f"# Generated by ionbus-build {__version__}"]
    for key, value in result.items():
        if key == "test":
            lines.extend(_test_lines(value, base, ""))
            continue
        if key != "outputs":
            lines.extend(_yaml({key: value}))
            continue
        lines.append("outputs:")
        for output in outputs:
            cfg = pending.get(output["name"], {})
            lines.extend(
                _yaml(
                    {
                        "item": [
                            {k: v for k, v in output.items() if k != "test"}
                        ]
                    }
                )[1:]
            )
            if output.get("test"):
                lines.extend(_test_lines(output["test"], cfg, "    "))
    return Recipe("\n".join(lines) + "\n", files, notes)


def _test_lines(test: dict, cfg: dict, indent: str) -> list[str]:
    platforms = strings(cfg, "test_platforms")
    lines = _yaml({"test": test}, indent)
    if not platforms:
        return lines
    for platform in platforms:
        _name(platform, "test platform")
    return [
        "{% if target_platform in " + json.dumps(platforms) + " %}",
        *lines,
        "{% endif %}",
    ]


def show(config: Config, compare: bool) -> None:
    import difflib
    import sys
    from dataclasses import replace

    from ..tags import _head_tag
    from .setup_plan import read

    old = read(config.root, (config.recipe / "meta.yaml").as_posix())
    if compare and old is None:
        raise ConfigurationError("No external recipe to compare")
    if config.generated is None and compare:
        config = replace(config, generated={}, outputs=(config.name.lower(),))
    version = "VERSION_PLACEHOLDER"
    if (config.root / ".git").exists():
        from ..tags import _git

        if _git(config.root, "rev-list", "-1", "--all") and (
            tag := _head_tag(config.root, config.policy.tag_prefix)
        ):
            version = tag.removeprefix(config.policy.tag_prefix)
    model = generate(config, version)
    for note in model.notes:
        print(note, file=sys.stderr)
    if compare and old is not None:
        print(
            "".join(
                difflib.unified_diff(
                    old.splitlines(True),
                    model.text.splitlines(True),
                    fromfile="current/meta.yaml",
                    tofile="generated/meta.yaml",
                )
            ),
            end="",
        )
    else:
        print(model.text, end="")
