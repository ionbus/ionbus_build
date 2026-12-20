"""Build and import a wheel outside the checkout, without network access."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path


def test_bootstrap(tmp_path: Path) -> None:
    root = Path(__file__).resolve().parents[1]
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    for name in (
        "__init__.py",
        "__main__.py",
        "tags.py",
        "version.py",
        "setup.py",
        "pyproject.toml",
        "README.md",
        "README_PIP.md",
        "MANIFEST.in",
        "LICENSE",
    ):
        shutil.copy(root / name, checkout)
    (checkout / "ionbus_build_design.md").touch()
    (checkout / "archive").mkdir()
    (checkout / "archive/iurp_feedback.md").touch()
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
        assert f"ionbus_build-{version}/README_PIP.md" in names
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
