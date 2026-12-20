from __future__ import annotations

from pathlib import Path

import pytest
from conftest import git
from ionbus_build.tags import InvalidTagError, VersionNotFoundError
from ionbus_build.version import get_version


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in (
        "PKG_VERSION",
        "PKG_NAME",
        "IONBUS_BUILD_VERSION_SAMPLE_DIST",
    ):
        monkeypatch.delenv(key, raising=False)


def project(root: Path) -> None:
    (root / "pyproject.toml").write_text(
        '[project]\nname="sample-dist"\n[tool.ionbus-build.version]\ntag_prefix="v"\n',
        encoding="utf-8",
    )


@pytest.mark.parametrize(
    "tag,expected", [("v1.2.3.4", "1.2.3.5"), ("v1.2.3rc2", "1.2.3rc3")]
)
def test_versions(repo: Path, tag: str, expected: str) -> None:
    project(repo)
    git(repo, "add", "pyproject.toml")
    git(repo, "commit", "-qm", "configure")
    git(repo, "tag", tag)
    assert get_version(project_root=repo) == tag[1:]
    git(repo, "commit", "-qm", "#major", "--allow-empty")
    version = get_version(project_root=repo)
    assert (
        version
        == f"{expected}.dev1+g{git(repo,'rev-parse','--short','HEAD')}"
    )
    assert version in (repo / "_version.py").read_text()


def test_nested_archive(repo: Path) -> None:
    git(repo, "tag", "v9.9.9")
    nested = repo / "sdist"
    nested.mkdir()
    project(nested)
    with pytest.raises(VersionNotFoundError):
        get_version(project_root=nested)
    (nested / "PKG-INFO").write_text("Version: 1.2.3\n")
    assert get_version(project_root=nested) == "1.2.3"


def test_scoped(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    project(repo)
    for key, value in {
        "PKG_NAME": "other",
        "PKG_VERSION": "5.4.3",
        "GIT_DESCRIBE_TAG": "9.9.9",
        "IONBUS_BUILD_VERSION_OTHER": "9.9.9",
    }.items():
        monkeypatch.setenv(key, value)
    with pytest.raises(VersionNotFoundError):
        get_version(project_root=repo)
    monkeypatch.setenv("PKG_NAME", "sample_dist")
    assert get_version(project_root=repo) == "5.4.3"
    monkeypatch.setenv("IONBUS_BUILD_VERSION_SAMPLE_DIST", "1.2.3")
    assert get_version(project_root=repo) == "1.2.3"
    monkeypatch.setenv("IONBUS_BUILD_VERSION_SAMPLE_DIST", "invalid")
    with pytest.raises(InvalidTagError):
        get_version(project_root=repo)


def test_archive_ignores_stale_file(tmp_path: Path) -> None:
    project(tmp_path)
    (tmp_path / "_version.py").write_text('__version__ = "0.9.0"\n')
    with pytest.raises(VersionNotFoundError):
        get_version(project_root=tmp_path)
    (tmp_path / "PKG-INFO").write_text("Version: 1.2.3\n")
    assert get_version(project_root=tmp_path) == "1.2.3"


def test_dirty_tagged_checkout(repo: Path) -> None:
    from ionbus_build.tags import VersionConflictError

    project(repo)
    git(repo, "add", "pyproject.toml")
    git(repo, "commit", "-qm", "version settings")
    git(repo, "tag", "v1.0.0")
    (repo / "dirty").touch()
    with pytest.raises(VersionConflictError, match="dirty"):
        get_version(project_root=repo)
