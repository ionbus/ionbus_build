"""Build and import a wheel outside the checkout, without network access."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

import pytest
from conftest import git


@pytest.mark.parametrize("exclude_tests", [False, True])
def test_bootstrap(tmp_path: Path, exclude_tests: bool) -> None:
    root = Path(__file__).resolve().parents[1]
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    for name in (
        "__init__.py",
        "__main__.py",
        "files.py",
        "backend.py",
        "tags.py",
        "version.py",
        "setup.py",
        "pyproject.toml",
        "README.md",
        "README_PIP.md",
        "README_AI.md",
        "README_SETUP.md",
        "README_RELEASE.md",
        "LICENSE",
    ):
        shutil.copy(root / name, checkout)
    (checkout / "tests").mkdir()
    for name in ("conftest.py", "test_build.py"):
        shutil.copy(root / "tests" / name, checkout / "tests")
    (checkout / "ionbus_build_design.md").touch()
    (checkout / "archive").mkdir()
    (checkout / "archive/iurp_feedback.md").touch()
    (checkout / "archive/old.py").touch()
    shutil.copytree(root / "release", checkout / "release")
    env = os.environ.copy()
    for key in (
        "PYTHONPATH",
        "PKG_NAME",
        "PKG_VERSION",
        "IONBUS_BUILD_VERSION_IONBUS_BUILD",
    ):
        env.pop(key, None)
    subprocess.run(
        [sys.executable, ".", "release", "--help"],
        cwd=checkout,
        env=env,
        check=True,
    )
    version = "1.0.0rc2"
    if exclude_tests:
        # Rebuild in place so stale build/lib files would be observable.
        def direct_wheel() -> list[str]:
            subprocess.run(
                [sys.executable, "-m", "build", "--wheel", "--no-isolation"],
                cwd=checkout,
                env=dict(env, IONBUS_BUILD_VERSION_IONBUS_BUILD=version),
                check=True,
            )
            with zipfile.ZipFile(
                next((checkout / "dist").glob("*.whl"))
            ) as built:
                return built.namelist()

        assert "ionbus_build/tests/conftest.py" in direct_wheel()
        config = checkout / "pyproject.toml"
        config.write_text(
            config.read_text().replace(
                "exclude_directories = [", 'exclude_directories = ["tests", '
            )
        )
        assert not any("/tests/" in n for n in direct_wheel())
    subprocess.run(
        [sys.executable, "-m", "build", "--sdist", "--no-isolation"],
        cwd=checkout,
        env=dict(env, IONBUS_BUILD_VERSION_IONBUS_BUILD=version),
        check=True,
    )
    archive = checkout / "dist" / f"ionbus_build-{version}.tar.gz"
    with tarfile.open(archive) as source:
        names = source.getnames()
        assert f"ionbus_build-{version}/_version.py" in names
        assert f"ionbus_build-{version}/LICENSE" in names
        assert f"ionbus_build-{version}/README.md" in names
        assert f"ionbus_build-{version}/README_PIP.md" in names
        assert f"ionbus_build-{version}/README_AI.md" in names
        for name in ("conftest.py", "test_build.py"):
            assert (
                f"ionbus_build-{version}/tests/{name}" in names
            ) != exclude_tests
        assert not any(
            n.endswith(("MANIFEST.in", "archive/old.py")) for n in names
        )
        assert not any(
            name.endswith(("iurp_feedback.md", "ionbus_build_design.md"))
            for name in names
        )
    subprocess.run(
        [
            sys.executable,
            "-m",
            "pip",
            "wheel",
            "--no-index",
            "--no-deps",
            "--no-build-isolation",
            str(archive),
        ],
        cwd=tmp_path,
        env=env,
        check=True,
    )
    wheel = tmp_path / f"ionbus_build-{version}-py3-none-any.whl"
    with zipfile.ZipFile(wheel) as result:
        assert "ionbus_build/_version.py" in result.namelist()
        assert "ionbus_build/files.py" in result.namelist()
        assert "ionbus_build/backend.py" in result.namelist()
        for name in ("conftest.py", "test_build.py"):
            assert (
                f"ionbus_build/tests/{name}" in result.namelist()
            ) != exclude_tests
        assert "ionbus_build/archive/old.py" not in result.namelist()
        for name in (
            "README.md",
            "README_PIP.md",
            "README_AI.md",
            "README_SETUP.md",
            "README_RELEASE.md",
        ):
            assert f"ionbus_build/{name}" in result.namelist()
        assert "ionbus_build/release/cli.py" in result.namelist()
        info = f"ionbus_build-{version}.dist-info"
        assert f"{info}/licenses/LICENSE" in result.namelist()
        metadata = result.read(f"{info}/METADATA").decode()
        assert "License-Expression: MIT" in metadata
        description = (checkout / "README_PIP.md").read_text(encoding="utf-8")
        assert metadata.split("\n\n", 1)[1].strip() == description.strip()
        entry = f"{info}/entry_points.txt"
        assert b"ionbus-build = ionbus_build.release:main" in result.read(
            entry
        )
        assert b"ionbus_build.backend:finalize_distribution" in result.read(
            entry
        )
        assert "ionbus_build/setup.py" not in result.namelist()
    subprocess.run(
        [
            sys.executable,
            "-IS",
            "-c",
            (
                "import sys; sys.path.insert(0,sys.argv[1]); "
                "import ionbus_build as ib; from ionbus_build.tags import next_version; "
                "assert ib.__version__ == sys.argv[2]; "
                "assert next_version(ib.__version__, '#prod') == '1.0.0'"
            ),
            str(wheel),
            version,
        ],
        cwd=tmp_path,
        env=env,
        check=True,
    )


def test_repeat_build_at_clean_tag(repo: Path) -> None:
    """Generated metadata must not turn a release into a dirty build."""
    root = Path(__file__).resolve().parents[1]
    # Exercise the consumer instructions, including generated bytecode.
    guide = (root / "README_SETUP.md").read_text(encoding="utf-8")
    ignores = guide.split("```gitignore\n", 1)[1].split("```", 1)[0]
    (repo / ".gitignore").write_text(ignores)
    (repo / "pyproject.toml").write_text(
        '[build-system]\nrequires=["setuptools", "wheel"]\n'
        'build-backend="setuptools.build_meta"\n'
        '[project]\nname="example-tools"\ndynamic=["version"]\n'
    )
    (repo / "setup.py").write_text(
        "from setuptools import setup\n"
        "from ionbus_build.version import get_version\n"
        "setup(version=get_version(), packages=['example_tools'], "
        "package_dir={'example_tools': '.'})\n"
    )
    (repo / "__init__.py").touch()
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "sample package")
    git(repo, "tag", "1.2.4")
    env = dict(os.environ, PYTHONPATH=str(root.parent))
    env.pop("IONBUS_BUILD_VERSION_EXAMPLE_TOOLS", None)
    env.pop("PKG_NAME", None)
    subprocess.run(
        [sys.executable, "-m", "py_compile", "__init__.py"],
        cwd=repo,
        env=env,
        check=True,
    )
    for _ in range(2):
        subprocess.run(
            [sys.executable, "-m", "build", "--no-isolation"],
            cwd=repo,
            env=env,
            check=True,
        )
        assert (
            git(repo, "status", "--porcelain", "--untracked-files=all") == ""
        )
        assert {path.name for path in (repo / "dist").iterdir()} == {
            "example_tools-1.2.4.tar.gz",
            "example_tools-1.2.4-py3-none-any.whl",
        }
