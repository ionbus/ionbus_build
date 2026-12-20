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
        "MANIFEST.in",
        "ionbus_build_design.md",
    ):
        shutil.copy(root / name, checkout)
    shutil.copytree(root / "release", checkout / "release")
    env = os.environ.copy()
    for key in (
        "PYTHONPATH",
        "PKG_NAME",
        "PKG_VERSION",
        "IONBUS_BUILD_VERSION_IONBUS_BUILD",
    ):
        env.pop(key, None)
    version = "1.0.0rc2"
    subprocess.run(
        [sys.executable, "-m", "build", "--sdist", "--no-isolation"],
        cwd=checkout,
        env=dict(env, IONBUS_BUILD_VERSION_IONBUS_BUILD=version),
        check=True,
    )
    archive = checkout / "dist" / f"ionbus_build-{version}.tar.gz"
    with tarfile.open(archive) as source:
        assert f"ionbus_build-{version}/_version.py" in source.getnames()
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
        entry = f"ionbus_build-{version}.dist-info/entry_points.txt"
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
