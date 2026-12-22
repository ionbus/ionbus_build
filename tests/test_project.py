"""Exercise setup in scratch directories without executing consumer code."""

from __future__ import annotations

import os
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

import pytest
from ionbus_build.release.cli import run
from ionbus_build.release.config import load_config
from ionbus_build.release.setup_plan import Plan

INIT = ["init", "--requires-python", ">=3.9"]


@pytest.fixture
def flat(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "tiny_tools"
    root.mkdir()
    monkeypatch.chdir(root)
    (root / "__init__.py").write_text(
        'raise AssertionError("must not import")\n'
    )
    return root


def snapshot(root: Path) -> dict[Path, bytes]:
    return {
        path: path.read_bytes() for path in root.rglob("*") if path.is_file()
    }


def test_read_only_then_repeat(
    flat: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    before = snapshot(flat)
    args = [*INIT, "--requirements-file", "--conda"]
    assert run(["check"]) == 1
    assert run([*args, "--dry-run"]) == 1
    assert run([*args, "--diff"]) == 1
    assert "+++ b/pyproject.toml" in capsys.readouterr().out
    assert snapshot(flat) == before
    assert run(args) == 0
    cfg = load_config(flat)
    assert (cfg.name, cfg.import_name) == ("tiny-tools", "tiny_tools")
    assert cfg.account is None
    assert cfg.channels == ("conda-forge", "ionbus")
    assert (
        "IONBUS_BUILD_VERSION_TINY_TOOLS"
        in (flat / "conda-recipe/meta.yaml").read_text()
    )
    assert "/dist/" in (flat / ".gitignore").read_text()
    assert "/build/" in (flat / ".gitignore").read_text()
    result = snapshot(flat)
    assert run(["check"]) == 0
    assert run(args) == 0
    assert snapshot(flat) == result
    assert (flat / "__init__.py").read_bytes() == before[flat / "__init__.py"]


@pytest.mark.parametrize("file", ["pyproject.toml", "setup.py", ".gitignore"])
def test_partial_setup(flat: Path, file: str) -> None:
    assert run(INIT) == 0
    target = flat / file
    target.unlink()
    before = snapshot(flat)
    assert run(INIT) == 0
    assert target.is_file()
    for path, content in before.items():
        assert path.read_bytes() == content


@pytest.mark.parametrize(
    "file,content",
    [
        ("pyproject.toml", "[invalid"),
        ("pyproject.toml", '[build-system]\nbuild-backend="another.backend"'),
        ("setup.py", "def :"),
        ("requirements.txt", "-e ../other"),
        ("native.pyx", ""),
        ("native.c", ""),
        ("setup.py", "setup(ext_modules=[])"),
    ],
)
def test_validate_before_writing(flat: Path, file: str, content: str) -> None:
    (flat / file).write_text(content)
    before = snapshot(flat)
    assert run([*INIT, "--conda"]) == 2
    assert snapshot(flat) == before


def test_custom_setup_is_never_executed(flat: Path) -> None:
    setup = flat / "setup.py"
    source = "raise AssertionError('never run this')\n"
    setup.write_text(source)
    assert run(INIT) == 1
    assert setup.read_text() == source
    assert run(["check"]) == 1


def test_conflicts(flat: Path) -> None:
    assert run(["init"]) == 2
    assert run([*INIT, "--name", "bad name"]) == 2
    assert run([*INIT, "--import-name", "../outside"]) == 2
    assert (
        run([*INIT, "--name", "my-dist", "--import-name", "tiny_tools"]) == 0
    )
    before = snapshot(flat)
    assert run([*INIT, "--name", "other"]) == 2
    assert run([*INIT, "--import-name", "other"]) == 2
    assert run(["init", "--requires-python", ">=3.11"]) == 2
    assert snapshot(flat) == before


def test_symlinks_and_collisions(flat: Path) -> None:
    target = flat.parent / "other"
    target.mkdir()
    try:
        (flat / "conda-recipe").symlink_to(target, target_is_directory=True)
    except OSError:
        pytest.skip("Symlinks unavailable")
    assert run([*INIT, "--conda"]) == 2
    assert not list(target.iterdir())
    assert not (flat / "pyproject.toml").exists()
    (flat / "setup.py").symlink_to(target / "missing.py")
    assert run(INIT) == 2
    assert not (target / "missing.py").exists()


def test_exclusive_creation(flat: Path) -> None:
    plan = Plan(flat)
    plan.add("setup.py", "generated")
    (flat / "setup.py").write_text("concurrent change")
    with pytest.raises(FileExistsError):
        plan.write()
    assert (flat / "setup.py").read_text() == "concurrent change"


@pytest.mark.parametrize("inline", [True, False])
def test_review_conda_dependencies(flat: Path, inline: bool) -> None:
    if inline:
        assert run(INIT) == 0
        toml = flat / "pyproject.toml"
        toml.write_text(
            toml.read_text().replace("# dependencies =", "dependencies =")
            + '\n[tool.ionbus-build]\nconda_channels=["conda-forge","ionbus"]\n'
        )
    else:
        (flat / "requirements.txt").write_text("requests>=2.31\n")
    assert run([*INIT, "--conda"]) == 1
    recipe = flat / "conda-recipe/meta.yaml"
    assert "for requests" in recipe.read_text()
    assert run(["check"]) == 1
    recipe.write_text(
        recipe.read_text().replace(
            "    # EDIT Verify the Conda name and version for requests",
            "    - requests >=2.31",
        )
    )
    assert run(["check"]) == 0


def test_no_ambiguous_packages(flat: Path) -> None:
    src = flat / "src" / "other"
    src.mkdir(parents=True)
    (src / "__init__.py").touch()
    assert run(INIT) == 2
    assert not (flat / "setup.py").exists()


@pytest.mark.parametrize("src", [False, True])
def test_real_build(flat: Path, src: bool) -> None:
    if src:
        package = flat / "src/tiny_tools"
        package.mkdir(parents=True)
        (flat / "__init__.py").rename(package / "__init__.py")
    (flat / "requirements.txt").write_text("requests>=2.31\n")
    assert run(INIT) == 0
    assert run(["check"]) == 0
    env = dict(
        os.environ,
        IONBUS_BUILD_VERSION_TINY_TOOLS="1.2.3",
        PYTHONPATH=str(Path(__file__).resolve().parents[2]),
    )
    subprocess.run(
        [sys.executable, "-m", "build", "--no-isolation"], check=True, env=env
    )
    with zipfile.ZipFile(next((flat / "dist").glob("*.whl"))) as wheel:
        assert "tiny_tools/_version.py" in wheel.namelist()
        assert "tiny_tools/setup.py" not in wheel.namelist()
        assert b"Requires-Dist: requests>=2.31" in wheel.read(
            "tiny_tools-1.2.3.dist-info/METADATA"
        )
    with tarfile.open(next((flat / "dist").glob("*.tar.gz"))) as archive:
        assert any(
            n.endswith("/requirements.txt") for n in archive.getnames()
        )


def test_proposed_edits_are_read_only(
    flat: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(INIT) == 0
    capsys.readouterr()
    file = flat / "pyproject.toml"
    file.write_text(
        file.read_text().replace(', "ionbus-build>=0.0.1.0,<2"', "")
    )
    (flat / ".gitignore").write_text("# local rules\n")
    before = snapshot(flat)
    assert run(["check", "--conda", "--diff"]) == 1
    diff = capsys.readouterr().out
    assert "+++ b/pyproject.toml" in diff
    assert '+conda_channels = ["conda-forge", "ionbus"]' in diff
    assert "+/build/" in diff
    assert "+++ b/conda-recipe/meta.yaml" in diff
    assert snapshot(flat) == before


def test_existing_project_name_wins(flat: Path) -> None:
    assert run([*INIT, "--name", "real-project"]) == 0
    (flat / "setup.py").unlink()
    assert run(["init"]) == 0
    assert '"real_project": "."' in (flat / "setup.py").read_text()


def test_never_assume_conda_host_from_runtime(flat: Path) -> None:
    assert run([*INIT, "--conda"]) == 0
    recipe = flat / "conda-recipe/meta.yaml"
    recipe.write_text(
        recipe.read_text().replace("    - ionbus-build >=0.0.1.0,<2", "")
        + "    # ionbus-build\n"
    )
    assert run(["check"]) == 1


def test_incompatible_configuration(flat: Path) -> None:
    (flat / "pyproject.toml").write_text(
        '[project]\nname="tools"\ndynamic=["dependencies"]\ndependencies=[]\n'
    )
    before = snapshot(flat)
    assert run(INIT) == 2
    assert snapshot(flat) == before
