"""Local Git fixtures with no remote or shared Git configuration."""

from __future__ import annotations

import runpy
import subprocess
import sys
from pathlib import Path

import pytest

root = Path(__file__).resolve().parents[1]
runpy.run_path(str(root / "__main__.py"))
# The optional legacy suite also compares against a sibling checkout.
if (root.parent / "ionbus_utils").is_dir():
    sys.path.insert(0, str(root.parent))


def git(path: Path, *args: str) -> str:
    return subprocess.check_output(
        ["git", "-C", str(path), *args], text=True
    ).strip()


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / "empty"))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for key in (
        "GIT_DIR",
        "GIT_INDEX_FILE",
        "GIT_WORK_TREE",
        "GIT_COMMON_DIR",
    ):
        monkeypatch.delenv(key, raising=False)
    git(tmp_path, "init", "-q", "-b", "main")
    git(tmp_path, "config", "user.name", "Test")
    git(tmp_path, "config", "user.email", "test@example.invalid")
    git(tmp_path, "commit", "--allow-empty", "-qm", "initial")
    return tmp_path
