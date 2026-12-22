"""Exercise setup in scratch directories without executing consumer code."""

from __future__ import annotations

import os
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

import pytest
from conftest import git
from ionbus_build.release.cli import run
from ionbus_build.release.config import load_config
from ionbus_build.release.dependencies import CONDA_NAMES, runtime
from ionbus_build.release.recipes import generate
from ionbus_build.release.setup_plan import Plan

INIT = ["init", "--requires-python", ">=3.9"]


@pytest.fixture
def flat(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "tiny_tools"
    root.mkdir()
    monkeypatch.chdir(root)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / "empty"))
    git(root, "init", "-q", "-b", "main")
    git(root, "config", "user.email", "test@example.invalid")
    git(root, "config", "user.name", "Test")
    (root / "__init__.py").write_text(
        'raise AssertionError("must not import")\n'
    )
    return root


def snapshot(root: Path) -> dict[Path, bytes]:
    return {
        path: path.read_bytes()
        for path in root.rglob("*")
        if path.is_file() and ".git" not in path.parts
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
    assert "setuptools>=84" in (flat / "pyproject.toml").read_text()
    assert not (flat / "conda-recipe").exists()
    recipe = generate(cfg).text
    assert "VERSION_PLACEHOLDER" in recipe
    host, runtime_deps = recipe.split("  run:", 1)
    assert "python >=3.11" in host and "setuptools >=84" in host
    assert "python >=3.9" in runtime_deps and "setuptools" not in runtime_deps
    assert "/dist/" in (flat / ".gitignore").read_text()
    assert "/build/" in (flat / ".gitignore").read_text()
    git(flat, "add", ".")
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
        assert run([*INIT, "--no-requirements-file", "--conda"]) == 0
        assert not (flat / "requirements.txt").exists()
        toml = flat / "pyproject.toml"
        toml.write_text(
            toml.read_text().replace("# dependencies =", "dependencies =")
        )
    else:
        (flat / "requirements.txt").write_text("requests>=2.31\n")
        assert run([*INIT, "--conda"]) == 0
    git(flat, "add", ".")
    assert run(["check"]) == 0
    assert runtime(flat) == ["requests >=2.31"]
    recipe = flat / "conda-recipe/meta.yaml"
    assert not recipe.exists()
    if not inline:
        (flat / "requirements.txt").write_text(
            "duckdb>=1.0\nfoo  # conda: bar\nbaz  # conda: skip\n"
            "# conda-only: another>=2\n"
        )
        assert runtime(flat) == ["python-duckdb >=1.0", "bar", "another >=2"]


def test_no_ambiguous_packages(flat: Path) -> None:
    src = flat / "src" / "other"
    src.mkdir(parents=True)
    (src / "__init__.py").touch()
    assert run(INIT) == 2
    assert not (flat / "setup.py").exists()


# Keep default test runs offline. Exercise the minimum in a separate
# target directory without downgrading the helper's own build backend.
BACKENDS = ["installed"]
if os.environ.get("IONBUS_TEST_SETUPTOOLS84"):
    BACKENDS.append("84.0.0")


@pytest.mark.parametrize("backend", BACKENDS)
@pytest.mark.parametrize("src", [False, True])
def test_real_build(
    flat: Path, src: bool, helper: Path, backend: str
) -> None:
    if src:
        package = flat / "src/tiny_tools"
        package.mkdir(parents=True)
        (flat / "__init__.py").rename(package / "__init__.py")
    base = flat / "src/tiny_tools" if src else flat
    (flat / "requirements.txt").write_text(
        "requests>=2.31  # conda: requests\n# conda-only: xyz\n"
    )
    (flat / "README_PIP.md").write_text("Description")
    (flat / "README.md").write_text("Other")
    for name in [
        "examples/nested/demo.py",
        "helpers/tool.py",
        "benchmarks/run.py",
        "tests/test_skip.py",
        "docs/info.md",
        "data/file.json",
        "hidden.py",
        "skip.txt",
        "py.typed",
        "extra.pyi",
        "extra.pkl.gz",
    ]:
        path = base / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
    if src:
        (flat / "tests").mkdir()
        (flat / "tests/test_external.py").touch()
    assert run(INIT) == 0
    assert (
        "from ionbus_build.files import package_options"
        in (flat / "setup.py").read_text()
    )
    with (flat / "pyproject.toml").open("a") as stream:
        stream.write(
            'include_extensions=[".md",".pkl.gz"]\ninclude_files=["data/*.json"]\nexclude_files=["hidden.py"]\nexclude_directories=["tests"]\n'
        )
    git(flat, "add", ".")
    git(flat, "commit", "-qm", "initial")
    clone = flat.parent / "clone" / flat.name
    git(flat, "clone", "-q", str(flat), str(clone))
    flat = clone
    assert not (
        flat / ("src/tiny_tools" if src else ".") / "_version.py"
    ).exists()
    os.chdir(flat)
    assert run(["check"]) == 0
    env = dict(
        os.environ,
        IONBUS_BUILD_VERSION_TINY_TOOLS="1.2.3",
        PYTHONPATH=str(helper),
    )
    if backend != "installed":
        env["PYTHONPATH"] = os.pathsep.join(
            [os.environ["IONBUS_TEST_SETUPTOOLS84"], str(helper)]
        )
        subprocess.run(
            [
                sys.executable,
                "-c",
                (
                    "import setuptools; "
                    f"assert setuptools.__version__ == {backend!r}"
                ),
            ],
            check=True,
            env=env,
        )
    subprocess.run(
        [sys.executable, "-m", "build", "--no-isolation"], check=True, env=env
    )
    with zipfile.ZipFile(next((flat / "dist").glob("*.whl"))) as wheel:
        for name in [
            "examples/nested/demo.py",
            "helpers/tool.py",
            "benchmarks/run.py",
            "docs/info.md",
            "data/file.json",
            "extra.pkl.gz",
        ]:
            assert "tiny_tools/" + name in wheel.namelist()
        for name in [
            "tests/test_skip.py",
            "hidden.py",
            "skip.txt",
            "py.typed",
            "extra.pyi",
        ]:
            assert "tiny_tools/" + name not in wheel.namelist()
        assert b"Description" in wheel.read(
            "tiny_tools-1.2.3.dist-info/METADATA"
        )
        assert "tiny_tools/_version.py" in wheel.namelist()
        assert "tiny_tools/setup.py" not in wheel.namelist()
        assert b"Requires-Dist: requests>=2.31" in wheel.read(
            "tiny_tools-1.2.3.dist-info/METADATA"
        )
    with tarfile.open(next((flat / "dist").glob("*.tar.gz"))) as archive:
        assert not any("/tests/" in n for n in archive.getnames())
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
        file.read_text().replace(', "ionbus-build>=1.0.2.0,<2"', "")
    )
    (flat / ".gitignore").write_text("# local rules\n")
    before = snapshot(flat)
    assert run(["check", "--conda", "--diff"]) == 1
    diff = capsys.readouterr().out
    assert "+++ b/pyproject.toml" in diff
    assert "check dependency channels" in diff
    assert "+/build/" in diff
    assert "+[tool.ionbus-build.conda]" in diff
    assert snapshot(flat) == before


def test_existing_project_name_wins(flat: Path) -> None:
    assert run([*INIT, "--name", "real-project"]) == 1
    (flat / "setup.py").unlink()
    assert run(["init"]) == 1
    assert '"real_project", "."' in (flat / "setup.py").read_text()


def legacy_recipe(flat: Path) -> Path:
    assert run(INIT) == 0
    recipe = flat / "conda-recipe/meta.yaml"
    recipe.parent.mkdir()
    recipe.write_text(
        """{% set version = environ["IONBUS_BUILD_VERSION_TINY_TOOLS"] %}
requirements:
  host:
    - ionbus-build >=1.0.2.0,<2
  run:
    - python >=3.9
{% for dep in environ["IONBUS_BUILD_CONDA_RUN"].split("|") if dep %}
    - {{ dep }}
{% endfor %}
test:
  imports:
    - tiny_tools
"""
    )
    with (flat / "pyproject.toml").open("a") as stream:
        stream.write('conda_channels = ["conda-forge", "ionbus"]\n')
    return recipe


def test_never_assume_conda_host_from_runtime(flat: Path) -> None:
    recipe = legacy_recipe(flat)
    recipe.write_text(
        recipe.read_text().replace("    - ionbus-build >=1.0.2.0,<2", "")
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


@pytest.fixture(scope="module")
def helper(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Supply the unreleased helper to the build frontend in isolation."""
    import shutil

    path = tmp_path_factory.mktemp("helper")
    root = Path(__file__).resolve().parents[1]
    shutil.copytree(
        root,
        path / "ionbus_build",
        ignore=shutil.ignore_patterns(
            ".git", "__pycache__", "dist", "build", "feedback", ".venv"
        ),
    )
    subprocess.run(
        [sys.executable, "-m", "build", "--wheel", "--no-isolation"],
        cwd=path / "ionbus_build",
        check=True,
        env=dict(os.environ, IONBUS_BUILD_VERSION_IONBUS_BUILD="1.0.2.0"),
    )
    with zipfile.ZipFile(
        next((path / "ionbus_build/dist").glob("*.whl"))
    ) as wheel:
        wheel.extractall(path / "installed")
    return path / "installed"


def test_empty_package(
    flat: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (flat / "__init__.py").unlink()
    (flat / "README.md").touch()
    assert run([*INIT, "--diff"]) == 1
    assert not (flat / "__init__.py").exists()
    assert run(INIT) == 0
    out = capsys.readouterr().out
    assert "OPTIONAL settings can stay" not in [
        line.strip() for line in out.splitlines() if "pyproject.toml:" in line
    ]
    assert 'readme = "README.md"' in (flat / "pyproject.toml").read_text()
    assert not (flat / "requirements.txt").exists()
    assert (flat / "_version.py").exists()
    (flat / "_version.py").unlink()
    subprocess.run(
        [
            sys.executable,
            "-c",
            "import tiny_tools; assert tiny_tools.__version__ == 'unknown'",
        ],
        cwd=flat.parent,
        check=True,
    )
    assert run(["init"]) == 0
    assert (flat / "_version.py").exists()


def test_tracking(flat: Path, capsys: pytest.CaptureFixture[str]) -> None:
    excludes = flat.parent / "ignore"
    excludes.write_text("*.txt\n*.egg-info/\n_version.py\n")
    git(flat, "config", "core.excludesFile", str(excludes))
    (flat / ".gitignore").write_text("**/__pycache__\nbuild\ndist/\n")
    assert run([*INIT, "--requirements-file"]) == 1
    git(flat, "add", ".")
    assert run(["check"]) == 1
    out = capsys.readouterr().out
    assert "git add -f -- requirements.txt" in out
    assert ".gitignore: add /_version.py\n" in out
    with (flat / ".gitignore").open("a") as stream:
        stream.write("/_version.py\n")
    git(flat, "add", "-f", "requirements.txt")
    git(flat, "add", ".gitignore")
    assert run(["check"]) == 0
    git(flat, "add", "-f", "_version.py")
    assert run(["check"]) == 1


def test_preview_and_dependency_warnings(
    flat: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (flat / "requirements.txt").write_text(
        "numpy==1.26.4\npytest>=8\nmylib @ https://example.org/test\n"
    )
    (flat / "helpers").mkdir()
    (flat / "helpers/util.py").touch()
    (flat / "dist").mkdir()
    (flat / "dist/generated.py").touch()
    assert run([*INIT, "--files", "--conda", "--dry-run"]) == 1
    out = capsys.readouterr().out
    assert "FILE tiny_tools/helpers/util.py" in out
    assert "generated.py" not in out
    assert "exact runtime pin" in out
    assert "PyPI rejects direct references" in out
    assert "confirm this is a runtime dependency" in out
    assert not (flat / "pyproject.toml").exists()


def test_unsupported_mapping(flat: Path) -> None:
    (flat / "requirements.txt").write_text(
        'backport; sys_platform == "win32"\n'
    )
    assert run([*INIT, "--conda"]) == 1
    with pytest.raises(ValueError, match="unsupported Conda"):
        runtime(flat)


def test_git_required(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    assert run(INIT) == 2
    assert not list(tmp_path.iterdir())


def test_preview_separates_planned_files(
    flat: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (flat / "__init__.py").unlink()
    (flat / "existing.py").touch()
    assert run(["check", "--files", "--requires-python", ">=3.9"]) == 1
    lines = capsys.readouterr().out.splitlines()
    assert "CREATE requirements.txt" not in lines
    assert "CREATE setup.py" in lines
    assert "NOTE FILE tiny_tools/__init__.py (package, planned)" in lines
    assert [line for line in lines if "Track for a fresh clone" in line] == [
        "REVIEW Track for a fresh clone: existing.py"
    ]


def test_version_reexport(
    flat: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (flat / "__init__.py").write_text("from .about import __version__\n")
    helper = flat / "about.py"
    helper.write_text(
        "raise AssertionError('never import helpers')\n"
        "try:\n    from ._version import __version__\n"
        "except ModuleNotFoundError:\n    __version__ = 'unknown'\n"
    )
    assert run(INIT) == 0
    git(flat, "add", ".")
    (flat / "_version.py").unlink()
    capsys.readouterr()
    assert run(["check"]) == 0
    output = capsys.readouterr().out
    assert "Builds create" not in output
    assert "Could not confirm" not in output
    helper.write_text("from ._version import __version__\n")
    assert run(["check"]) == 0
    assert "Could not confirm" in capsys.readouterr().out


def test_shared_conda_names(
    flat: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(CONDA_NAMES, "sample", "python-sample")
    (flat / "requirements.txt").write_text(
        "sample>=1\n# conda-only: other>=2\n"
    )
    recipe = legacy_recipe(flat)
    assert runtime(flat) == ["python-sample >=1", "other >=2"]
    raw = recipe.read_text()
    recipe.write_text(
        raw[: raw.index("{% for dep")]
        + "    - python-sample >=1\n    - other >=2\n"
        + raw[raw.index("test:") :]
    )
    git(flat, "add", ".")
    assert run(["check"]) == 0
    recipe.write_text(recipe.read_text().replace("python-sample", "sample"))
    assert run(["check"]) == 0
    (flat / "requirements.txt").write_text("sample  # conda: special-name\n")
    assert run(["check"]) == 1


def test_legacy_file_import() -> None:
    from ionbus_build.files import package_options
    from ionbus_build.release.files import package_options as original

    assert package_options is original


def test_manifest_review(
    flat: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    manifest = flat / "MANIFEST.in"
    manifest.write_text("exclude helpers.py\n")
    assert run(INIT) == 1
    assert "REVIEW MANIFEST.in" in capsys.readouterr().out
    git(flat, "add", ".")
    before = snapshot(flat)
    assert run(["check", "--files"]) == 1
    assert "REVIEW MANIFEST.in" in capsys.readouterr().out
    assert snapshot(flat) == before
    assert manifest.read_text() == "exclude helpers.py\n"
    manifest.unlink()
    assert run(["check"]) == 0


@pytest.mark.parametrize("src", [False, True])
@pytest.mark.parametrize("automatic", [True, False])
def test_readme_selection(
    flat: Path,
    helper: Path,
    src: bool,
    automatic: bool,
    capsys: pytest.CaptureFixture[str],
) -> None:
    base = flat
    if src:
        base = flat / "src/tiny_tools"
        base.mkdir(parents=True)
        (flat / "__init__.py").rename(base / "__init__.py")
    (flat / "README_PIP.md").write_text("Metadata description")
    defaults = {"README_AI.md", "README_blah.md", "docs/ReadMe_Extra.MD"}
    for name in defaults | {
        "notes.md",
        "README_keep.md",
        "README_skip.md",
        "private/README.md",
        "README.md.bak",
    }:
        target = base / name
        target.parent.mkdir(exist_ok=True)
        target.touch()
    assert run(INIT) == 0
    config = flat / "pyproject.toml"
    assert "include_readmes = true" in config.read_text().splitlines()
    if not automatic:
        config.write_text(
            config.read_text().replace(
                "include_readmes = true", "include_readmes = false"
            )
        )
    with config.open("a") as stream:
        stream.write(
            'include_files = ["README_keep.md", "README_skip.md"]\n'
            'exclude_files = ["README_skip.md"]\n'
            'exclude_directories = ["private"]\n'
        )
    git(flat, "add", ".")
    assert run(["check", "--files"]) == 0
    report = capsys.readouterr().out
    expected = {"README_keep.md"}
    if automatic:
        expected.update(defaults)
        if not src:
            expected.add("README_PIP.md")
    subprocess.run(
        [sys.executable, "-m", "build", "--no-isolation"],
        env=dict(
            os.environ,
            PYTHONPATH=str(helper),
            IONBUS_BUILD_VERSION_TINY_TOOLS="1.2.3",
        ),
        check=True,
    )
    with zipfile.ZipFile(next((flat / "dist").glob("*.whl"))) as wheel:
        actual = {
            n.removeprefix("tiny_tools/")
            for n in wheel.namelist()
            if n.startswith("tiny_tools/") and not n.endswith(".py")
        }
        assert actual == expected
        assert b"Metadata description" in wheel.read(
            "tiny_tools-1.2.3.dist-info/METADATA"
        )
    for name in defaults | {
        "README_keep.md",
        "README_skip.md",
        "private/README.md",
    }:
        assert (f"FILE tiny_tools/{name} " in report) == (name in expected)


def test_readme_flag_requires_boolean(flat: Path) -> None:
    assert run(INIT) == 0
    config = flat / "pyproject.toml"
    config.write_text(
        config.read_text().replace(
            "include_readmes = true", 'include_readmes = "false"'
        )
    )
    with pytest.raises(ValueError, match="include_readmes must be a boolean"):
        load_config(flat)


@pytest.mark.parametrize("conda", [True, False])
def test_optional_settings_example(flat: Path, conda: bool) -> None:
    args = [*INIT, "--conda"] if conda else INIT
    assert run(args) == 0
    config = flat / "pyproject.toml"
    original = load_config(flat)
    assert original.account is None
    lines = config.read_text().split("[tool.ionbus-build]\n")[1].splitlines()
    settings = [
        line.removeprefix("# ")
        for line in lines
        if " = " in line or line.startswith(("# [tool.", "[tool."))
    ]
    assert "[tool.ionbus-build.version]" in settings
    assert all(
        any(line.startswith(key + " = ") for line in settings)
        for key in original.policy.__dataclass_fields__
    )
    header = config.read_text().split("[tool.ionbus-build]")[0]
    config.write_text(header + "[tool.ionbus-build]\n" + "\n".join(settings))
    example = load_config(flat)
    assert example.policy == original.policy
    assert example.account == "your-organization"
    assert example.channels == ("conda-forge", "ionbus")
