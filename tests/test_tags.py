"""Standard and legacy policies, independent of release tooling."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
from conftest import git
from ionbus_build import tags as t


@pytest.mark.parametrize(
    "subject,three,four",
    [
        ("#major", "2.0.0", "2.0.0.0"),
        ("update #MiNor (#45)", "1.3.0", "1.3.0.0"),
        ("#inc", "1.2.4", "1.2.4.0"),
        ("#incremental", "1.2.4", "1.2.4.0"),
        ("fixes #123 in parser", "1.2.4", "1.2.4.0"),
        ("#rc", "1.2.4rc1", "1.2.4.0rc1"),
        ("#minor #rc", "1.3.0rc1", "1.3.0.0rc1"),
        ("#bugfix #rc", "1.2.4rc1", "1.2.3.5rc1"),
        *[
            (m, "1.2.4", "1.2.3.5")
            for m in ("#fix", "#patch", "#bug", "#bugfix")
        ],
    ],
)
def test_increments(subject: str, three: str, four: str) -> None:
    for parts, expected in [((1, 2, 3), three), ((1, 2, 3, 4), four)]:
        assert t.next_version(".".join(map(str, parts)), subject) == expected
        assert (
            t.next_version_from_components(parts, None, subject) == expected
        )


@pytest.mark.parametrize("base", ["1.2.3", "1.2.3.4"])
def test_rc(base: str) -> None:
    for marker in ("#production", "#prod"):
        assert t.next_version(base + "rc2", marker) == base
    for marker in ("#rc", "update"):
        assert t.next_version(base + "rc2", marker) == base + "rc3"
    for subject in ("#minor", "#prod #rc"):
        with pytest.raises(t.VersionConflictError):
            t.next_version(base + "rc2", subject)
    for subject in ("#major #minor", "#prod"):
        with pytest.raises(t.VersionConflictError):
            t.next_version(base, subject)


def test_copied_policy() -> None:
    policy = replace(t.LEGACY_POLICY, tag_prefix="v")
    assert t.next_version("v2.0", "#minor #45", policy=policy) == "2.1"
    assert t.next_version("v1.2.3rc2", "#minor", policy=policy) == "1.2.3rc3"
    assert t.next_version("v1.2.3", "#include", policy=policy) == "1.2.4"
    with pytest.raises(t.InvalidTagError, match="too short"):
        t.next_version("v1.2.3", "#bugfix", policy=policy)
    with pytest.raises(t.InvalidTagError):
        t.next_version("v1.2.3a1", "update", policy=policy)
    assert (
        t.next_version_from_components((1, 2, 3), 1, "update", policy=policy)
        == "1.2.3rc2"
    )


def test_reject_unknown() -> None:
    for subject in ("#minr", "#include"):
        with pytest.raises(t.UnknownMarkerError):
            t.next_version("1.2.3", subject)
    for version in ("1.2", "1.2.3.4.5", "v1.2.3", "bad"):
        with pytest.raises(t.InvalidTagError):
            t.next_version(version, "update")


def test_git(repo: Path) -> None:
    policy = replace(t.DEFAULT_POLICY, tag_prefix="v")
    with pytest.raises(t.NoPreviousTagError):
        t.next_version_from_git(repo)
    git(repo, "tag", "-a", "v1.2.3", "-m", "version")
    for tag in ("vfoo", "vbar", "reviewed"):
        git(repo, "commit", "--allow-empty", "-qm", "update #minor")
        git(repo, "tag", tag)
    git(repo, "checkout", "--detach", "-q")
    before = git(repo, "show-ref")
    assert t.next_version_from_git(repo, policy=policy) == "1.3.0"
    assert git(repo, "show-ref") == before
    git(repo, "tag", "v1.3.0")
    with pytest.raises(t.AlreadyTaggedError):
        t.next_version_from_git(repo, policy=policy)
    git(repo, "tag", "v1.3.1")
    with pytest.raises(t.VersionConflictError):
        t.next_version_from_git(repo, policy=policy)
    with pytest.raises(t.GitCommandError):
        t.next_version_from_git(repo / "missing")


def test_merge(repo: Path) -> None:
    git(repo, "tag", "1.0.0")
    git(repo, "checkout", "-qb", "feature")
    git(repo, "commit", "--allow-empty", "-qm", "feature #major")
    git(repo, "checkout", "-q", "main")
    git(repo, "merge", "--no-ff", "-qm", "Merge #12", "feature")
    with pytest.warns(UserWarning, match="Merge"):
        assert t.next_version_from_git(repo) == "1.0.1"
