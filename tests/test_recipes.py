"""A single dependency declaration drives pip and generated Conda recipes."""

from __future__ import annotations

import shlex
import sys
from pathlib import Path
from unittest.mock import patch

import pytest
from ionbus_build.release.cli import run
from ionbus_build.release.config import ConfigurationError, load_config
from ionbus_build.release.recipes import generate


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "pyproject.toml").write_text("""
[build-system]
requires=["setuptools>=84","wheel"]
[project]
name="demo"
requires-python=">=3.9"
dependencies=["duckdb>=1","pip-only", "backport; python_version < '3.10'"]
[project.optional-dependencies]
web=["web_server~=2.4"]
all=["demo[web]","web_server~=2.4"]
[tool.ionbus-build.conda_names]
duckdb="custom-duckdb"
pip-only=false
web-server="conda-web"
[tool.ionbus-build.conda]
conda_only=["git>=2"]
[[tool.ionbus-build.conda.outputs]]
name="demo-web"
extras=["all"]
""")
    return tmp_path


def test_overrides(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(["dependencies", "--extra", "all", "--extra", "web"]) == 0
    cmd = shlex.split(capsys.readouterr().out)
    assert cmd == [
        "python",
        "-m",
        "pip",
        "install",
        "duckdb>=1",
        "pip-only",
        "backport; python_version < '3.10'",
        "web_server~=2.4",
    ]
    with patch("subprocess.run") as call:
        call.return_value.returncode = 7
        assert run(["dependencies", "--install", "--extra", "all"]) == 7
        call.assert_called_once_with([sys.executable, *cmd[1:]], check=False)
    assert run(["dependencies", "--format", "requirements"]) == 0
    assert capsys.readouterr().out.splitlines() == cmd[4:7]
    assert run(["dependencies", "--format", "conda", "--extra", "web"]) == 0
    specs = capsys.readouterr().out.splitlines()
    assert specs == [
        "custom-duckdb >=1",
        "backport",
        "conda-web >=2.4,<3",
        "git >=2",
    ]
    assert run(["show-recipe"]) == 0
    out = capsys.readouterr()
    assert all(item in out.out for item in specs)
    assert "pip-only" not in out.out and "pip-only -> SKIPPED" in out.err
    assert "pin_subpackage" in out.out
    assert list(project.iterdir()) == [project / "pyproject.toml"]


def test_compare(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    recipe = project / "conda-recipe/meta.yaml"
    recipe.parent.mkdir()
    recipe.write_text("original\n")
    assert run(["show-recipe"]) == 1
    assert run(["show-recipe", "--compare"]) == 0
    assert "-original" in capsys.readouterr().out
    assert recipe.read_text() == "original\n"


@pytest.mark.parametrize(
    "old,new",
    [
        ("demo[web]", "demo[all]"),
        ("demo[web]", "demo[missing]"),
        ("git>=2", "git>=2; os_name"),
        ("pip-only=false", "pip-only=true"),
        ('extras=["all"]', 'extends=["demo-web"]'),
        ('web-server="conda-web"', 'web_server="x"\nweb-server="y"'),
    ],
)
def test_invalid(project: Path, old: str, new: str) -> None:
    file = project / "pyproject.toml"
    file.write_text(file.read_text().replace(old, new))
    with pytest.raises(ConfigurationError):
        generate(load_config(project))


def test_sdist(project: Path) -> None:
    file = project / "pyproject.toml"
    file.write_text(
        file.read_text().replace("conda_only=", 'source="sdist"\nconda_only=')
    )
    config = load_config(project)
    with pytest.raises(ConfigurationError, match="sdist"):
        generate(config, preview=False)
    archive = project / "demo.tar.gz"
    archive.write_bytes(b"abc")
    recipe = generate(config, archive=archive, preview=False)
    assert archive.as_uri() in recipe.text
    assert "ba7816bf8f01cfea" in recipe.text


def test_legacy(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    file = project / "pyproject.toml"
    file.write_text("""[project]
name="demo"
dynamic=["dependencies"]
[tool.setuptools.dynamic]
dependencies={file="requirements.txt"}
[tool.ionbus-build.conda_names]
duckdb="custom"
""")
    req = project / "requirements.txt"
    req.write_text("duckdb  # conda: preferred\n# conda-only: git\n")
    assert run(["dependencies", "--format", "conda"]) == 0
    assert capsys.readouterr().out == "preferred\ngit\n"
    assert run(["dependencies", "--format", "requirements"]) == 0
    assert capsys.readouterr().out == "duckdb\n"
    req.write_text("--index-url example\n")
    with patch("subprocess.run") as call:
        assert run(["dependencies", "--install"]) == 1
        call.assert_not_called()
