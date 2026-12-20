"""Optional reference tests against an installed or sibling ionbus_utils."""

from __future__ import annotations

from pathlib import Path

import pytest
from conftest import git
from ionbus_build.tags import LEGACY_POLICY, next_version_from_components
from packaging.version import Version

legacy = pytest.importorskip(
    "ionbus_utils.git_utils", exc_type=ModuleNotFoundError
)


@pytest.mark.parametrize(
    "previous,subject,expected",
    [
        ("1.2.3.4", "update #minor", "1.3.0.0"),
        ("1.2.3.4", "update #include", "1.2.4.0"),
        ("1.2.3.4", "update #bugfix #45", "1.2.3.5"),
        ("1.2.3.4", "update #prod", "1.2.4.0"),
        ("1.2.3.4rc2", "update #major", "1.2.3.4rc3"),
        ("1.2.3.4rc2", "update #production", "1.2.3.4"),
        ("1.2.3.4.5", "update", "1.2.4.0.0"),
        ("1.2.3.4.5", "update #bugfix", "1.2.3.5.0"),
        ("1", "update #major", "2"),
        ("1.2", "update #major", "2.0"),
        ("1!2.0", "update #minor", "2.1"),
        ("1!2.0.3", "update", "2.0.4"),
        ("v1.2.3", "update", "1.2.4"),
        ("1.2.3a1", "update", "1.2.3rc2"),
        ("1.2.3b1", "update", "1.2.3rc2"),
        ("1.2.3rc1", "update", "1.2.3rc2"),
        ("1.2.3.post1", "update", "1.2.4"),
        ("1.2.3-rc1", "update", "1.2.4"),
    ],
)
def test_existing_calculation(
    repo: Path, previous: str, subject: str, expected: str
) -> None:
    git(repo, "tag", previous)
    git(repo, "commit", "-qm", subject, "--allow-empty")
    assert legacy.auto_generate_tag(str(repo)) == expected
    tag = legacy.get_latest_tag(str(repo))
    assert tag is not None
    parsed = Version(tag)
    assert (
        next_version_from_components(
            parsed.release,
            parsed.pre[1] if parsed.pre else None,
            subject,
            policy=LEGACY_POLICY,
        )
        == expected
    )


@pytest.mark.parametrize(
    "subject,message",
    [
        ("fixes #123 in parser", "Unknown tag #123 found"),
        ("update (#45)", "Unknown tag (#45) found"),
        ("update #bugfix", "Version [1, 2, 3] is too short"),
    ],
)
def test_existing_error(repo: Path, subject: str, message: str) -> None:
    git(repo, "tag", "1.2.3")
    git(repo, "commit", "-qm", subject, "--allow-empty")
    with pytest.raises(RuntimeError) as caught:
        legacy.auto_generate_tag(str(repo))
    assert str(caught.value) == message
