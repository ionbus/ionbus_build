"""Read-only release plans. No tag creation, build or upload is executed."""

from __future__ import annotations

import argparse
import os
import shlex
import shutil
import sys
from importlib.util import find_spec
from pathlib import Path

from .. import __version__
from ..tags import IonBusBuildError, _git
from ..version import _key
from .config import Config, ConfigurationError, load_config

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
    sub = parser.add_subparsers(required=True)
    cmd = sub.add_parser(
        "release",
        allow_abbrev=False,
        help="Inspect a release plan without executing it",
    )
    cmd.add_argument("mode", choices=MODES)
    cmd.add_argument(
        "--dry-run",
        action="store_true",
        required=True,
        help="Only preview is available in this milestone",
    )
    cmd.add_argument(
        "--tag", action="store_true", help="Plan a new local release tag"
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
    config: Config, args: argparse.Namespace, version: str, errors: list[str]
) -> None:
    building = args.mode == "all" or args.mode.startswith("build")
    sending = args.mode == "all" or args.mode.startswith("send")
    pip = not args.mode.endswith("-conda")
    recipe = (config.root / config.recipe / "meta.yaml").is_file()
    conda = not args.mode.endswith("-pip") and recipe
    commands = []
    uploads = []
    conda_uploads = []
    if args.mode.endswith("-conda") and not recipe:
        errors.append(f"No {config.recipe}/meta.yaml")
    elif not recipe and not args.mode.endswith("-pip"):
        print("Conda skipped (no recipe)")
    if building:
        print(
            "Build environment: "
            f"IONBUS_BUILD_VERSION_{_key(config.name)}={version}"
        )
    if pip:
        base = f"dist/{_key(config.name).lower()}-{version}"
        wheel = f"{base}-py3-none-any.whl"
        source = f"{base}.tar.gz"
        if not building:
            alternatives = {source, f"dist/{config.name}-{version}.tar.gz"}
            archives = [
                file
                for file in alternatives
                if (config.root / file).is_file()
            ]
            if len(archives) != 1:
                errors.append(f"Expected exactly one sdist for {version}")
            else:
                source = archives[0]
            if not (config.root / wheel).is_file():
                errors.append(f"Missing {wheel}")
        print(f"Python artifacts: {wheel}, {source}")
        if building:
            commands.append("python -m build")
            if not _has_entry_point("build"):
                errors.append("Missing build module")
        if sending:
            if not _has_entry_point("twine"):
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
        directory = "dist/conda-local" if args.allow_dirty else "dist/conda"
        if building:
            channels = " ".join(f"-c {name}" for name in config.channels)
            commands.append(
                f"conda build {shlex.quote(str(config.recipe))} {channels} "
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
                files = [
                    p
                    for p in (config.root / "dist/conda").glob(f"*/{pattern}")
                    if p.is_file() and p.name.endswith((".conda", ".tar.bz2"))
                ]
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
        print(f"Would run: {command}")
    print(
        "Pending: artifact metadata verification"
        + (" after build" if building else "")
    )


def _preview(config: Config, args: argparse.Namespace) -> int:
    from .git import plan_tag, verify_remote

    root = config.root
    if Path(_git(root, "rev-parse", "--show-toplevel")).resolve() != root:
        raise ConfigurationError("Run from the project's Git root")
    if args.allow_dirty and (args.mode != "build-conda" or args.tag):
        raise ConfigurationError(
            "--allow-dirty requires build-conda without --tag"
        )
    sending = args.mode == "all" or args.mode.startswith("send")
    errors = []
    prefix = os.environ.get("VIRTUAL_ENV") or os.environ.get("CONDA_PREFIX")
    print(f"Dry run: {config.name} / {args.mode}")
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
                f"Would run: git tag -a {shlex.quote(tag.tag)} "
                f"-m 'auto-tag {tag.tag}' {tag.commit}"
            )
    if args.allow_downgrade:
        print("WARNING: downgrade override enabled")
    if sending:
        if args.allow_unpushed:
            print("WARNING: remote ancestry bypassed (--allow-unpushed)")
        try:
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
    if tag:
        _artifacts(config, args, tag.version, errors)
        if sending:
            print(
                "After publication, manually run: "
                f"git push {config.remote} {tag.tag}"
            )
    else:
        print("SKIP: artifact and upload planning require a valid version")
    if _git(root, "rev-parse", "HEAD") != commit:
        errors.append("HEAD changed during preview")
    for error in errors:
        print(f"BLOCKED: {error}", file=sys.stderr)
    print("Dry run complete. No tag, build, upload or push performed.")
    return int(bool(errors))


def run(argv: list[str]) -> int:
    args = _parser().parse_args(argv)
    try:
        return _preview(load_config(Path.cwd()), args)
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
