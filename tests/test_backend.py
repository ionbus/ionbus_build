"""Exercise the installed entry point without downloading build tools."""

from __future__ import annotations

import os
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest
from conftest import git
from ionbus_build import backend
from ionbus_build.release.cli import run
from ionbus_build.release.config import ConfigurationError, load_config
from ionbus_build.release.recipes import generate


@pytest.fixture
def consumer(repo: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = repo / "sample_tools"
    root.mkdir()
    (repo / ".git").rename(root / ".git")
    monkeypatch.chdir(root)
    assert run(["init", "--requires-python", ">=3.9", "--conda"]) == 0
    git(root, "add", ".")
    git(root, "commit", "-qm", "New package")
    git(root, "tag", "1.2.3.4")
    return root


def test_new_project(
    consumer: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert not (consumer / "setup.py").exists()
    config = load_config(consumer)
    assert config.use_backend
    assert "ionbus-build >=1.1.0.0,<2" in generate(config).text
    assert run(["check", "--files"]) == 0
    assert "Candidate files only" not in capsys.readouterr().out
    file = consumer / "pyproject.toml"
    file.write_text(file.read_text().replace(">=1.1.0.0,<2", ">=1.0.0,<2"))
    assert run(["check"]) == 1
    assert "ionbus-build>=1.1.0.0" in capsys.readouterr().out


def test_conflicting_script_never_runs(consumer: Path) -> None:
    script = consumer / "setup.py"
    script.write_text('open("executed", "w").close()')
    assert run(["init"]) == 2
    assert run(["check"]) == 2
    with pytest.raises(ConfigurationError, match="conflicts with setup.py"):
        backend.get_requires_for_build_wheel()
    assert not (consumer / "executed").exists()
    assert script.is_file()


@pytest.mark.parametrize(
    "suffix",
    [
        '[tool.setuptools.dynamic]\nversion={attr="sample_tools.__version__"}',
        '[tool.setuptools]\npackages=["sample_tools"]',
        '[tool.setuptools.data-files]\n"share/demo"=["notes.txt"]',
        '[tool.setuptools]\nscript-files=["run.sh"]',
        "[tool.setuptools_scm]",
    ],
)
def test_incompatible_providers(consumer: Path, suffix: str) -> None:
    with (consumer / "pyproject.toml").open("a") as stream:
        stream.write("\n" + suffix + "\n")
    assert run(["check"]) == 2


def test_legacy_setup(consumer: Path, helper: Path) -> None:
    file = consumer / "pyproject.toml"
    file.write_text(
        file.read_text().replace(
            "ionbus_build.backend", "setuptools.build_meta"
        )
    )
    assert run(["init"]) == 0
    script = consumer / "setup.py"
    cfg = consumer / "setup.cfg"
    cfg.write_text("[options]\nzip_safe = False\n")
    before = script.read_bytes()
    assert run(["init"]) == 0
    assert script.read_bytes() == before
    assert cfg.read_text() == "[options]\nzip_safe = False\n"
    subprocess.run(
        [sys.executable, "-m", "build", "--wheel", "--no-isolation"],
        check=True,
        env=dict(
            os.environ,
            PYTHONPATH=str(helper),
            IONBUS_BUILD_VERSION_SAMPLE_TOOLS="1.2.3",
        ),
    )
    with zipfile.ZipFile(next((consumer / "dist").glob("*.whl"))) as wheel:
        assert "sample_tools/_version.py" in wheel.namelist()
        assert "sample_tools/setup.py" not in wheel.namelist()


def test_editable_and_repeated_hooks(consumer: Path, helper: Path) -> None:
    # Invoke both kinds of backend in a single process to catch state leaks.
    plain = consumer.parent / "unrelated"
    plain.mkdir()
    (plain / "other.py").touch()
    (plain / "pyproject.toml").write_text(
        '[build-system]\nrequires=["setuptools"]\nbuild-backend="setuptools.build_meta"\n'
        '[project]\nname="other"\nversion="2.4"\n[tool.ionbus-build]\nunknown=true\n'
    )
    dest = consumer.parent / "installed"
    dest.mkdir()
    env = dict(os.environ, PYTHONPATH=str(helper))
    env.pop("IONBUS_BUILD_VERSION_SAMPLE_TOOLS", None)
    subprocess.run(
        [
            sys.executable,
            "-c",
            """
import os, sys, zipfile
from pathlib import Path
from setuptools import build_meta
from ionbus_build import backend
root = Path.cwd()
dest = Path(sys.argv[1])
for hook in (backend.prepare_metadata_for_build_wheel,
             backend.prepare_metadata_for_build_editable):
    assert hook(str(dest)).startswith('sample_tools-1.2.3.4')
wheel = backend.build_editable(str(dest))
with zipfile.ZipFile(dest / wheel) as archive:
    archive.extractall(dest)
os.chdir(root.parent / 'unrelated')
assert build_meta.build_wheel(str(dest)).startswith('other-2.4')
assert not Path('_version.py').exists()
os.chdir(root)
assert backend.build_wheel(str(dest)).startswith('sample_tools-1.2.3.4')
""",
            str(dest),
        ],
        env=env,
        check=True,
    )
    assert git(consumer, "status", "--porcelain") == ""
    for value in ("first", "edited"):
        (consumer / "__init__.py").write_text(f"value={value!r}\n")
        subprocess.run(
            [
                sys.executable,
                "-I",
                "-c",
                (
                    "import site,sys; site.addsitedir(sys.argv[1]); "
                    "import sample_tools; assert sample_tools.value == sys.argv[2]"
                ),
                str(dest),
                value,
            ],
            cwd=dest,
            check=True,
        )


def test_inactive_hook_and_python_floor(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    backend.finalize_distribution(object())
    monkeypatch.setattr(sys, "version_info", (3, 10, 0))
    for hook in (
        backend.get_requires_for_build_wheel,
        backend.get_requires_for_build_sdist,
        backend.get_requires_for_build_editable,
    ):
        with pytest.raises(RuntimeError, match="3.11"):
            hook()


def test_license_inputs(
    consumer: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    file = consumer / "pyproject.toml"
    file.write_text(
        file.read_text().replace(
            "[project]", '[project]\nlicense-files = ["LICENSE*"]'
        )
    )
    assert run(["check"]) == 1
    assert "missing license LICENSE*" in capsys.readouterr().out
    license_file = consumer / "LICENSE.md"
    license_file.write_text("License text")
    git(consumer, "add", license_file.name)
    assert run(["check"]) == 0


@pytest.mark.parametrize(
    "hook",
    [
        "get_requires_for_build_sdist",
        "get_requires_for_build_wheel",
        "get_requires_for_build_editable",
    ],
)
def test_discovery_without_plugin(
    consumer: Path, monkeypatch: pytest.MonkeyPatch, hook: str
) -> None:
    from setuptools import build_meta

    monkeypatch.setattr(build_meta, hook, lambda: ["extra"])
    assert getattr(backend, hook)() == ["extra"]
    backend.finalize_distribution(object())


@pytest.mark.parametrize(
    "hook",
    [
        "build_sdist",
        "build_wheel",
        "build_editable",
        "prepare_metadata_for_build_wheel",
        "prepare_metadata_for_build_editable",
    ],
)
def test_missing_plugin_fails_closed(
    consumer: Path, monkeypatch: pytest.MonkeyPatch, hook: str
) -> None:
    from setuptools import build_meta

    monkeypatch.setattr(build_meta, hook, str)
    with pytest.raises(ConfigurationError, match="did not run"):
        getattr(backend, hook)()
    backend.finalize_distribution(object())


GENERATED_CFG = "[egg_info]\ntag_build = \ntag_date = 0\n\n"


@pytest.mark.parametrize("name", ["setup.cfg", "MANIFEST.in"])
def test_checkout_rejects_extra_files(consumer: Path, name: str) -> None:
    path = consumer / name
    path.write_text(
        GENERATED_CFG if name == "setup.cfg" else "include notes.txt"
    )
    # Even stale archive metadata cannot override a checkout's rules.
    (consumer / "PKG-INFO").write_text("Version: 1.2.3\n")
    for cmd in ("init", "check"):
        assert run([cmd]) == 2
    with pytest.raises(ConfigurationError, match=name):
        backend.get_requires_for_build_wheel()
    assert path.is_file()


@pytest.mark.parametrize("name", ["setup.cfg", "MANIFEST.in"])
def test_new_project_preserves_conflicts(
    repo: Path, name: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(repo)
    (repo / name).touch()
    assert (
        run(["init", "--requires-python", ">=3.9", "--import-name", "demo"])
        == 2
    )
    assert (repo / name).is_file()
    assert not (repo / "pyproject.toml").exists()
    assert not (repo / "setup.py").exists()


def test_sdist_exception_is_narrow(consumer: Path, tmp_path: Path) -> None:
    root = tmp_path / "archive"
    root.mkdir()
    (root / "pyproject.toml").write_bytes(
        (consumer / "pyproject.toml").read_bytes()
    )
    cfg = root / "setup.cfg"
    cfg.write_text(GENERATED_CFG)
    with pytest.raises(ConfigurationError, match="setup.cfg"):
        load_config(root)
    (root / "PKG-INFO").write_text("Name: sample-tools\nVersion: 1.2.3.4\n")
    assert load_config(root).use_backend
    for content in (
        "",
        "[options]\npy_modules = helpers",
        GENERATED_CFG + "[metadata]\n",
        GENERATED_CFG.replace("tag_build = ", "tag_build = .post2"),
        GENERATED_CFG.replace("tag_date = 0", "tag_date = 1"),
    ):
        cfg.write_text(content)
        with pytest.raises(ConfigurationError, match="setup.cfg"):
            load_config(root)
    cfg.write_text(GENERATED_CFG)
    (root / "MANIFEST.in").touch()
    with pytest.raises(ConfigurationError, match="MANIFEST.in"):
        load_config(root)


def test_release_checks_plugin_before_tagging(
    consumer: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from importlib import metadata

    monkeypatch.setattr(metadata, "entry_points", lambda **kwargs: ())
    assert run(["release", "build-pip", "--dry-run", "--allow-unpushed"]) == 1
    assert "backend-capable" in capsys.readouterr().err
