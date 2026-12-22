"""Build into temporary locations and retain only checked release files."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from ..tags import IonBusBuildError, _git
from ..version import _key
from .artifacts import ArtifactError, verify_conda, verify_python
from .config import Config


def _save(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.parent.is_symlink():
        raise ArtifactError(f"Unsafe artifact destination {target.parent}")
    with TemporaryDirectory(dir=target.parent) as temp:
        staged = Path(temp) / source.name
        shutil.copyfile(source, staged)
        staged.replace(target)
    print(f"Saved {target}")


def _run(command: list[str], cwd: Path, env: dict[str, str]) -> str:
    print("Running", *command, flush=True)
    result = subprocess.run(
        command,
        cwd=cwd,
        env=env,
        stdin=subprocess.DEVNULL,
        check=False,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        errors="replace",
    )
    if result.returncode:
        # Tool output may contain credential-bearing channel URLs.
        stage = (
            "Conda render"
            if "--output" in command
            else (
                "Conda build"
                if command[0] == "conda-build"
                else "Python build"
            )
        )
        raise IonBusBuildError(
            f"{stage} failed (exit {result.returncode}). "
            "Check build dependencies and run the underlying command locally."
        )
    return result.stdout


def _environment(config: Config, version: str) -> dict[str, str]:
    env = os.environ.copy()
    for key in (
        "TWINE_PASSWORD",
        "ANACONDA_API_TOKEN",
        "BINSTAR_API_TOKEN",
        "CONDA_SOURCE_SDIST_URL",
    ):
        env.pop(key, None)
    env[f"IONBUS_BUILD_VERSION_{_key(config.name)}"] = version
    return env


def _export_sources(config: Config, temp: Path) -> Path:
    """Keep ignored and untracked checkout files out of release builds."""
    work = temp / "source"
    work.mkdir()
    _git(
        config.root,
        "checkout-index",
        "--all",
        f"--prefix={work.as_posix()}/",
    )
    return work


def build_python(
    config: Config, version: str, *, frontend: bool
) -> tuple[Path, Path]:
    env = _environment(config, version)
    with TemporaryDirectory(prefix="ib-python-") as temp:
        work = _export_sources(config, Path(temp).resolve())
        if frontend:
            command = [sys.executable, "-m", "build", "--no-isolation"]
        else:
            command = [sys.executable, "setup.py", "sdist", "bdist_wheel"]
        _run(command, work, env)
        files = verify_python(config, version, work / "dist")
        for artifact in files:
            _save(artifact, config.root / "dist" / artifact.name)
    return verify_python(config, version, config.root / "dist")


def build_conda(config: Config, version: str, *, local: bool) -> list[Path]:
    env = _environment(config, version)
    destination = config.root / "dist" / ("conda-local" if local else "conda")
    override = os.environ.get("IONBUS_BUILD_TMPDIR")
    with TemporaryDirectory(prefix="ib-", dir=override) as temp:
        stage = Path(temp).resolve()
        if stage.is_relative_to(config.root):
            raise IonBusBuildError(
                "Choose IONBUS_BUILD_TMPDIR outside the checkout"
            )
        # Recipes using source.path = .. package the recipe's parent.
        # Render and build from the same export, separate from --croot.
        work = config.root if local else _export_sources(config, stage)
        recipe = work / config.recipe
        if config.generated is not None:
            from .config import load_config
            from .recipes import generate

            exported = load_config(work)
            archive = None
            if config.generated.get("source") == "sdist":
                _, archive = verify_python(
                    config, version, config.root / "dist"
                )
            recipe = stage / "recipe"
            generate(exported, version, archive=archive, preview=False).stage(
                recipe
            )
            meta = ""
        else:
            meta = (recipe / "meta.yaml").read_text(encoding="utf-8")
        from .dependencies import RUN_KEY, runtime

        if RUN_KEY in meta:
            env[RUN_KEY] = "|".join(runtime(work))
        if "CONDA_SOURCE_SDIST_URL" in meta:
            _, source = verify_python(config, version, config.root / "dist")
            env["CONDA_SOURCE_SDIST_URL"] = source.as_uri()

        root = stage / "croot"
        command = [
            "conda-build",
            str(recipe),
            "--croot",
            str(root),
            "--no-anaconda-upload",
        ]
        for channel in config.channels:
            command.extend(["-c", channel])
        output = _run([*command, "--output"], work, env)
        planned = [
            Path(line.strip()).resolve()
            for line in output.splitlines()
            if line.strip().endswith((".conda", ".tar.bz2"))
            and Path(line.strip()).is_absolute()
        ]
        if (
            len(planned) != len(config.outputs)
            or len(set(planned)) != len(planned)
            or any(p.parent.parent != root for p in planned)
        ):
            raise ArtifactError("Unexpected Conda output paths or count")
        if config.generated is not None:
            for output_name in config.outputs:
                prefix = f"{output_name}-{version}-"
                if (
                    sum(
                        p.name.startswith(prefix)
                        and p.parent.name == "noarch"
                        for p in planned
                    )
                    != 1
                ):
                    raise ArtifactError(
                        f"Unexpected rendered output for {output_name}"
                    )
        _run(command, work, env)
        files = verify_conda(root, config, version)
        if set(planned) != set(files):
            raise ArtifactError("Conda outputs differ from rendered paths")
        for artifact in files:
            _save(
                artifact, destination / artifact.parent.name / artifact.name
            )
    return verify_conda(destination, config, version)
