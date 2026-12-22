"""Plan and execute releases with shared preflight checks."""

from __future__ import annotations

import argparse
import os
import shlex
import shutil
import sys
from importlib.util import find_spec
from pathlib import Path
from typing import TYPE_CHECKING

from .. import __version__
from ..tags import IonBusBuildError, _git
from ..version import _key
from .config import Config, ConfigurationError, load_config

if TYPE_CHECKING:
    from .execute import Steps

MODES = (
    "all",
    "build",
    "send",
    "build-pip",
    "build-conda",
    "send-pip",
    "send-conda",
)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="ionbus-build", allow_abbrev=False)
    sub = parser.add_subparsers(required=True, dest="command")
    for name, description in (
        ("check", "Inspect package setup without writing files."),
        ("init", "Create missing packaging files without overwriting."),
    ):
        setup = sub.add_parser(name, allow_abbrev=False, help=description)
        setup.add_argument("--name", help="Distribution name")
        setup.add_argument("--import-name", help="Python package name")
        setup.add_argument(
            "--requires-python", help="Runtime range, e.g. >=3.9"
        )
        setup.add_argument(
            "--conda", action="store_true", help="Include a Conda recipe"
        )
        setup.add_argument(
            "--requirements-file",
            action=argparse.BooleanOptionalAction,
            help="Use requirements.txt instead of inline project dependencies",
        )
        setup.add_argument(
            "--files",
            action="store_true",
            help="Preview package contents",
        )
        setup.add_argument(
            "--diff",
            action="store_true",
            help="Show file and configuration suggestions without writing",
        )
        if name == "init":
            setup.add_argument(
                "--dry-run",
                action="store_true",
                help="Show the plan without writing",
            )
    deps = sub.add_parser(
        "dependencies",
        allow_abbrev=False,
        help="Print or install runtime dependencies without the project.",
    )
    deps.add_argument(
        "--extra",
        action="append",
        default=[],
        help="Include an optional group (repeatable)",
    )
    deps.add_argument(
        "--format", choices=("pip", "requirements", "conda"), default="pip"
    )
    deps.add_argument(
        "--install",
        action="store_true",
        help="Install with this interpreter's pip",
    )
    preview = sub.add_parser(
        "show-recipe",
        allow_abbrev=False,
        help="Preview a generated Conda recipe.",
    )
    preview.add_argument(
        "--compare",
        action="store_true",
        help="Diff against an existing recipe without changing it",
    )
    cmd = sub.add_parser(
        "release",
        allow_abbrev=False,
        help="Build or publish artifacts. Use --dry-run to preview.",
    )
    cmd.add_argument("mode", choices=MODES)
    cmd.add_argument(
        "--dry-run",
        action="store_true",
        help="Check the plan without tagging, building or uploading",
    )
    cmd.add_argument(
        "--tag",
        action="store_true",
        help="Create and verify an annotated local tag",
    )
    cmd.add_argument(
        "--push",
        action="store_true",
        help="Push the branch before uploads and the release tag after success",
    )
    cmd.add_argument(
        "--version",
        help="Version for --tag, optionally including the configured prefix",
    )
    cmd.add_argument(
        "--allow-downgrade",
        action="store_true",
        help="Permit a lower explicit version",
    )
    cmd.add_argument(
        "--any-branch",
        action="store_true",
        help="Check the current branch against its remote counterpart",
    )
    cmd.add_argument(
        "--allow-unpushed",
        action="store_true",
        help="Bypass remote ancestry check",
    )
    cmd.add_argument(
        "--allow-dirty",
        action="store_true",
        help="Only for build-conda without --tag",
    )
    return parser


def _has_entry_point(name: str) -> bool:
    """An empty build/ directory can look like a namespace package."""
    try:
        return find_spec(f"{name}.__main__") is not None
    except ModuleNotFoundError as exc:
        if exc.name not in {name, f"{name}.__main__"}:
            raise
        return False


def _artifacts(
    config: Config,
    args: argparse.Namespace,
    version: str,
    steps: Steps,
    errors: list[str],
) -> tuple[bool, bool]:
    from .artifacts import ArtifactError, conda_paths, python_paths

    building, sending, pip, conda = (
        steps.building,
        steps.sending,
        steps.python,
        steps.conda,
    )
    frontend = twine = False
    commands = []
    uploads = []
    conda_uploads = []
    if args.mode.endswith("-conda") and not conda:
        errors.append(f"No {config.recipe}/meta.yaml")
    elif not conda and not args.mode.endswith("-pip"):
        print("Conda skipped (no recipe)")
    if building:
        print(
            "Build environment: "
            f"IONBUS_BUILD_VERSION_{_key(config.name)}={version}"
        )
    if pip:
        try:
            wheel, source = python_paths(Path("dist"), config.name, version)
        except ArtifactError as exc:
            errors.append(str(exc))
            return False, False
        if not building:
            if not source.is_file():
                errors.append(f"Expected exactly one sdist for {version}")
            if not wheel.is_file():
                errors.append(f"Missing {wheel}")
        print(f"Python artifacts: {wheel}, {source}")
        if building:
            if config.use_backend:
                from importlib.metadata import entry_points

                plugins = entry_points(
                    group="setuptools.finalize_distribution_options"
                )
                if not any(
                    ep.value == "ionbus_build.backend:finalize_distribution"
                    for ep in plugins
                ):
                    errors.append(
                        "Install a backend-capable ionbus-build in the "
                        "active environment before a non-isolated build"
                    )
            frontend = _has_entry_point("build")
            if frontend:
                commands.append("python -m build --no-isolation")
            elif (config.root / "setup.py").is_file() and find_spec(
                "setuptools"
            ) is not None:
                commands.append("python setup.py sdist bdist_wheel")
            else:
                errors.append("Missing build module")
        twine = _has_entry_point("twine")
        if sending:
            if not twine:
                errors.append("Missing twine module")
            print(
                "PyPI credentials: "
                + (
                    "TWINE_PASSWORD present"
                    if os.getenv("TWINE_PASSWORD")
                    else "no environment token detected"
                )
                + "; keyring and upload authorization unverified"
            )
            uploads.append(f"python -m twine upload {wheel} {source} (PyPI)")
    if conda:
        if building:
            from .dependencies import RUN_KEY, runtime

            recipe = config.root / config.recipe / "meta.yaml"
            if config.generated is not None:
                from .recipes import generate

                model = generate(config, version)
                for note in model.notes:
                    print("Conda", note)
                if config.generated.get("source") == "sdist" and not pip:
                    from .artifacts import verify_python

                    verify_python(config, version, config.root / "dist")
            elif RUN_KEY in recipe.read_text(encoding="utf-8"):
                print("Conda runtime:", runtime(config.root))
        if find_spec("conda_package_streaming") is None:
            errors.append("Missing conda-package-streaming for verification")
        directory = "dist/conda-local" if args.allow_dirty else "dist/conda"
        if building:
            recipe_arg = (
                "<generated>"
                if config.generated is not None
                else shlex.quote(str(config.recipe))
            )
            channels = " ".join(f"-c {name}" for name in config.channels)
            commands.append(
                f"conda-build {recipe_arg} {channels} "
                "--croot <temporary> --no-anaconda-upload"
            )
            if not shutil.which("conda-build"):
                errors.append("Missing conda-build")
        if sending and not config.account:
            errors.append(
                "Configure anaconda_user before sending Conda packages"
            )
        if sending and not shutil.which("anaconda"):
            errors.append("Missing anaconda-client")
        if sending:
            print("Anaconda.org login and authorization unverified")
        for name in config.outputs:
            pattern = f"{name}-{version}-*"
            print(f"Conda artifact: {directory}/<subdir>/{pattern}")
            if not building:
                files = conda_paths(config.root / "dist/conda", name, version)
                if len(files) != 1:
                    errors.append(
                        f"Expected one saved artifact for {name} {version}"
                    )
            if sending and config.account:
                conda_uploads.append(
                    f"anaconda -s anaconda.org upload -u {config.account} "
                    f"<verified {name} {version}>",
                )
    for command in commands + conda_uploads + uploads:
        print(f"Planned: {command}")
    print(
        "Pending: artifact metadata verification"
        + (" after build" if building else "")
    )

    return frontend, twine


def _release(config: Config, args: argparse.Namespace) -> int:
    from .execute import Steps, execute
    from .git import (
        branch_push_args,
        plan_tag,
        push_command,
        push_tag,
        verify_remote,
    )

    root = config.root
    if Path(_git(root, "rev-parse", "--show-toplevel")).resolve() != root:
        raise ConfigurationError("Run from the project's Git root")
    if args.allow_dirty and (args.mode != "build-conda" or args.tag):
        raise ConfigurationError(
            "--allow-dirty requires build-conda without --tag"
        )
    steps = Steps.select(args.mode, config.has_conda)
    sending = steps.sending
    if args.push and not sending:
        raise ConfigurationError("--push requires all or a send mode")
    if args.push and args.allow_unpushed:
        raise ConfigurationError("--push conflicts with --allow-unpushed")
    errors = []
    prefix = os.environ.get("VIRTUAL_ENV") or os.environ.get("CONDA_PREFIX")
    print(
        "Dry run:" if args.dry_run else "Release:",
        config.name,
        "/",
        args.mode,
    )
    tool = __version__ if __version__ != "unknown" else "unversioned checkout"
    print(f"IonBus Build {tool} ({Path(__file__).resolve()})")
    print(f"Python {sys.version.split()[0]}: {sys.executable}")
    if (prefix and Path(prefix).resolve() != Path(sys.prefix).resolve()) or (
        not prefix and sys.prefix == sys.base_prefix
    ):
        errors.append("Activate a Pixi, Conda or virtual environment")
    branch = _git(root, "branch", "--show-current")
    dirty = bool(_git(root, "--no-optional-locks", "status", "--porcelain"))
    print(
        f"Branch: {branch or 'detached HEAD'}"
        f"; tree: {'dirty' if dirty else 'clean'}"
    )
    if dirty and args.allow_dirty:
        print("WARNING: dirty local Conda build allowed")
    if args.any_branch:
        print("WARNING: local branch check bypassed")
    if not args.any_branch and branch != config.branch:
        errors.append(
            f"Expected branch {config.branch} (or use --any-branch)"
        )
    if dirty and not args.allow_dirty:
        errors.append("Release requires a clean Git tree")
    commit = _git(root, "rev-parse", "HEAD")
    try:
        tag = plan_tag(
            config,
            create=args.tag,
            commit=commit,
            version=args.version,
            allow_downgrade=args.allow_downgrade,
        )
    except IonBusBuildError as exc:
        errors.append(str(exc))
        tag = None
    if tag:
        print(
            f"HEAD: {tag.commit[:12]}; "
            f"current release: {tag.previous or 'none'}"
        )
        print(f"Release version: {tag.version}; tag: {tag.tag}")
        if tag.notice:
            print(f"WARNING: {tag.notice}")
        if tag.create:
            print(
                f"Planned: git tag -a {shlex.quote(tag.tag)} "
                f"-m 'auto-tag {tag.tag}' {tag.commit}"
            )
    if args.allow_downgrade:
        print("WARNING: downgrade override enabled")
    if sending:
        if steps.python and (
            os.getenv("TWINE_REPOSITORY", "pypi") != "pypi"
            or os.getenv(
                "TWINE_REPOSITORY_URL", "https://upload.pypi.org/legacy/"
            ).rstrip("/")
            != "https://upload.pypi.org/legacy"
        ):
            errors.append(
                "Only production PyPI is supported. "
                "Check the Twine destination."
            )
        if args.allow_unpushed:
            print("WARNING: remote ancestry bypassed (--allow-unpushed)")
        try:
            if args.push and tag:
                push = branch_push_args(config, tag, branch)
                if push:
                    command = shlex.join(["git", *push])
                    print(f"Planned before publication: {command}")
                else:
                    print(f"Remote: {config.remote}/{branch} is up to date")
            else:
                status = verify_remote(
                    config,
                    commit,
                    plan=tag,
                    branch=branch if args.any_branch else config.branch,
                    allow_unpushed=args.allow_unpushed,
                )
                print(f"Remote: {status}")
        except IonBusBuildError as exc:
            errors.append(str(exc))
    else:
        print("Remote: skipped for local build")
    frontend = twine = False
    if tag:
        frontend, twine = _artifacts(config, args, tag.version, steps, errors)
        if sending and args.push:
            print(f"Planned after publication: {push_command(config,tag)}")
        elif sending and args.dry_run:
            print(
                "After publication, manually run: "
                f"git push {config.remote} {tag.tag}"
            )
    else:
        print("SKIP: artifact and upload planning require a valid version")
    if _git(root, "rev-parse", "HEAD") != commit:
        errors.append("HEAD changed during preflight")
    for error in errors:
        print(f"BLOCKED: {error}", file=sys.stderr)
    if args.dry_run:
        print("Dry run complete. No tag, build, upload or push performed.")
        return int(bool(errors))
    if errors or tag is None:
        return 1
    execute(
        config,
        tag,
        steps,
        branch,
        allow_dirty=args.allow_dirty,
        allow_unpushed=args.allow_unpushed,
        frontend=frontend,
        twine=twine,
        push=args.push,
    )
    if args.push:
        push_tag(config, tag, branch, allow_unpushed=args.allow_unpushed)
    elif sending:
        print(f"Published. Push manually: git push {config.remote} {tag.tag}")
    return 0


def run(argv: list[str]) -> int:
    args = _parser().parse_args(argv)
    if args.command in {"init", "check"}:
        from .project import run_setup

        return run_setup(Path.cwd(), args)
    try:
        if args.command == "dependencies":
            from .dependencies import command

            return command(Path.cwd(), args)
        if args.command == "show-recipe":
            from .recipes import show

            show(load_config(Path.cwd(), compare=args.compare), args.compare)
            return 0
        return _release(load_config(Path.cwd()), args)
    except ModuleNotFoundError as exc:
        if exc.name not in {"packaging", "build", "twine"}:
            raise
        print(
            f"Missing {exc.name}. Install ionbus-build[release].",
            file=sys.stderr,
        )
    except (IonBusBuildError, OSError) as exc:
        print(f"BLOCKED: {exc}", file=sys.stderr)
    return 1
