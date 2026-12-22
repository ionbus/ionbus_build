"""Exercise the planner with disposable projects and local Git remotes."""

from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import patch

import pytest
from conftest import git
from ionbus_build import tags
from ionbus_build.release import main
from ionbus_build.release.cli import run
from ionbus_build.release.config import ConfigurationError, load_config
from ionbus_build.release.git import plan_tag, verify_remote
from ionbus_build.version import get_version


@pytest.fixture
def project(repo: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(repo)
    monkeypatch.setenv("VIRTUAL_ENV", sys.prefix)
    (repo / "pyproject.toml").write_text(
        '[project]\nname="sample-dist"\n[tool.ionbus-build]\n',
        encoding="utf-8",
    )
    git(repo, "add", "pyproject.toml")
    git(repo, "commit", "-qm", "project")
    return repo


def configure(root: Path, settings: str) -> None:
    with (root / "pyproject.toml").open("a", encoding="utf-8") as stream:
        stream.write(settings + "\n")


def remote(root: Path) -> Path:
    bare = root.parent / (root.name + ".git")
    git(root, "clone", "-q", "--bare", str(root), str(bare))
    git(root, "remote", "add", "origin", str(bare))
    return bare


def test_config(project: Path) -> None:
    neutral = load_config(project)
    assert neutral.channels == ("conda-forge",) and neutral.account is None
    assert neutral.import_name == "sample_dist"
    configure(
        project,
        """conda_channels=["conda-forge","ionbus"]
anaconda_user="ionbus"
import_name="other"
[tool.ionbus-build.version]
tag_prefix="v"
rules="legacy"
marker_matching="prefix"
unknown_markers="ignore"
ignore_issue_references=false""",
    )
    cfg = load_config(project)
    assert cfg.policy.rules == tags.VersionRules.LEGACY
    assert (
        cfg.channels == ("conda-forge", "ionbus") and cfg.account == "ionbus"
    )
    assert cfg.import_name == "other"
    git(project, "commit", "-am", "configure release")
    git(project, "tag", "v2.0.0")
    assert get_version() == "2.0.0"
    git(
        project,
        "commit",
        "--allow-empty",
        "-qm",
        "update #minorchange #unknown",
    )
    assert plan_tag(cfg, create=True).tag == "v2.1.0"


@pytest.mark.parametrize(
    "settings",
    [
        "unknown=2",
        'profile="default"',
        'profile="ionbus"',
        'conda_recipe="../x"',
        'conda_outputs=["a","a"]',
        'conda_channels="channel"',
        "[tool.ionbus-build.version]\nignore_issue_references=3",
        '[tool.ionbus-build.version]\nmarker_matching="bad"',
        '[tool.ionbus-build.version]\ntag_prefix="--help"',
        "[tool.ionbus-build.version]\nunknown_key=true",
    ],
)
def test_invalid_settings(project: Path, settings: str) -> None:
    configure(project, settings)
    with pytest.raises(ConfigurationError):
        load_config(project)


@pytest.mark.parametrize("version", ["0.0.1.0", "1.0.0"])
def test_first_release(
    version: str,
    project: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    remote(project)
    monkeypatch.setenv("TWINE_PASSWORD", "hidden-token")
    before = git(project, "show-ref")
    files = set(project.iterdir())
    with patch("ionbus_build.release.cli.find_spec", return_value=True):
        assert (
            run(
                ["release", "all", "--tag", "--version", version, "--dry-run"]
            )
            == 0
        )
    out, err = capsys.readouterr()
    assert "hidden-token" not in out + err
    assert "HEAD reachable from origin/main" in out
    assert f"git push origin {version}" in out
    assert "Conda skipped" in out
    assert f"IONBUS_BUILD_VERSION_SAMPLE_DIST={version}" in out
    assert f"sample_dist-{version}-py3-none-any.whl" in out
    assert git(project, "show-ref") == before
    assert set(project.iterdir()) == files
    assert not (project / ".git/FETCH_HEAD").exists()


def test_increment_from_zero_baseline(project: Path) -> None:
    git(project, "tag", "0.0.0.0")
    cfg = load_config(project)
    assert plan_tag(cfg, create=False).version == "0.0.0.0"
    git(project, "commit", "--allow-empty", "-qm", "Initial release")
    assert plan_tag(cfg, create=True).version == "0.0.1.0"


def test_tag_rules(project: Path) -> None:
    cfg = load_config(project)
    with pytest.raises(tags.NoPreviousTagError):
        plan_tag(cfg, create=True)
    git(project, "tag", "2.0.0")
    assert plan_tag(cfg, create=False).version == "2.0.0"
    with pytest.raises(tags.AlreadyTaggedError):
        plan_tag(cfg, create=True, version="3.0.0")
    git(project, "commit", "-qm", "fix #patch", "--allow-empty")
    assert plan_tag(cfg, create=True).tag == "2.0.1"
    with pytest.raises(tags.VersionConflictError, match="Downgrade"):
        plan_tag(cfg, create=True, version="1.0.0")
    assert (
        plan_tag(cfg, create=True, version="1.0.0", allow_downgrade=True).tag
        == "1.0.0"
    )
    git(project, "checkout", "-qb", "other")
    git(project, "commit", "-qm", "unrelated", "--allow-empty")
    git(project, "tag", "v1.0.0.0")
    git(project, "checkout", "-q", "main")
    for version in ("1.0.0", "2.0.0.0", "2.0.0"):
        with pytest.raises(tags.VersionConflictError, match="Equivalent"):
            plan_tag(cfg, create=True, version=version, allow_downgrade=True)


def test_remote_checks_live_history(project: Path) -> None:
    cfg = load_config(project)
    bare = remote(project)
    older = git(project, "rev-parse", "HEAD")
    git(project, "commit", "-qm", "unpublished", "--allow-empty")
    newer = git(project, "rev-parse", "HEAD")
    git(project, "update-ref", "refs/remotes/origin/main", newer)
    with pytest.raises(tags.GitCommandError, match="not reachable"):
        verify_remote(cfg, newer)
    git(
        bare,
        "fetch",
        "-q",
        str(project),
        "main:refs/heads/main",
        "--update-head-ok",
    )
    assert "reachable" in verify_remote(cfg, older)
    assert not (project / ".git/FETCH_HEAD").exists()


def test_blocked_and_overrides(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    args = ["release", "all", "--dry-run", "--tag", "--version", "1.0.0"]
    git(project, "checkout", "-qb", "feature")
    (project / "dirty").touch()
    with patch("ionbus_build.release.cli.find_spec", return_value=True):
        assert run(args) == 1
        errors = capsys.readouterr().err
        assert "clean Git tree" in errors and "Expected branch" in errors
        assert "Cannot verify live branch" in errors
        (project / "dirty").unlink()
        assert run([*args, "--any-branch"]) == 1
        remote(project)
        assert run([*args, "--any-branch", "--allow-unpushed"]) == 0
        assert "WARNING" in capsys.readouterr().out
    assert not git(project, "tag")


@pytest.mark.parametrize(
    "flags",
    [
        "--version 1.0.0",
        "--allow-downgrade --tag",
        "--allow-dirty",
        "--tag --version invalid",
    ],
)
def test_bad_flags(project: Path, flags: str) -> None:
    assert run(["release", "build", "--dry-run", *flags.split()]) == 1
    assert not git(project, "tag")


def test_missing_remote_blocks_execution(project: Path) -> None:
    assert run(["release", "all", "--tag", "--version", "1.0.0"]) == 1
    assert not git(project, "tag")


def test_conda(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    configure(
        project,
        'conda_channels=["conda-forge","ionbus"]\n'
        'anaconda_user="ionbus"\nconda_outputs=["base","extra"]',
    )
    (project / "conda-recipe").mkdir()
    (project / "conda-recipe/meta.yaml").touch()
    git(project, "tag", "1.2.3")
    with patch("shutil.which", return_value="installed"):
        assert (
            run(["release", "build-conda", "--dry-run", "--allow-dirty"]) == 0
        )
    out = capsys.readouterr().out
    assert "dist/conda-local/" in out and "dist/conda/" not in out
    assert "extra-1.2.3-" in out and "base-1.2.3-" in out
    assert "-c conda-forge -c ionbus" in out
    assert not (project / "dist").exists()


@pytest.mark.parametrize("minor", [9, 10])
def test_cli_guard(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    minor: int,
) -> None:
    monkeypatch.setattr(sys, "version_info", (3, minor))
    assert main() == 2
    assert "require Python 3.11 or later" in capsys.readouterr().err


def test_send_selection(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    configure(
        project,
        'conda_channels=["conda-forge","ionbus"]\n'
        'anaconda_user="ionbus"\nconda_outputs=["base","extra"]',
    )
    (project / "conda-recipe").mkdir()
    (project / "conda-recipe/meta.yaml").touch()
    (project / ".gitignore").write_text("dist/\n")
    git(project, "add", ".")
    git(project, "commit", "-qm", "Add recipe")
    git(project, "tag", "1.0.0")
    remote(project)
    dist = project / "dist"
    conda = dist / "conda/noarch"
    conda.mkdir(parents=True)
    (dist / "sample_dist-1.0.0-py3-none-any.whl").touch()
    (dist / "sample-dist-1.0.0.tar.gz").touch()
    (dist / "sample_dist-11.0.0.tar.gz").touch()
    (conda / "base-1.0.0-0.conda").touch()
    args = ["release", "send", "--dry-run", "--allow-unpushed"]
    with (
        patch("shutil.which", return_value="installed"),
        patch("ionbus_build.release.cli.find_spec", return_value=True),
    ):
        assert run(args) == 1
        assert "extra 1.0.0" in capsys.readouterr().err
        (conda / "extra-1.0.0-0.conda").touch()
        assert run(args) == 0
        out = capsys.readouterr().out
        assert out.index("anaconda -s") < out.index("twine upload")
        assert "11.0.0" not in out
        (dist / "sample_dist-1.0.0.tar.gz").touch()
        assert run(args) == 1
        assert "exactly one sdist" in capsys.readouterr().err


def test_local_build_offline(
    project: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    git(project, "tag", "1.0.0")
    args = ["release", "build-pip", "--dry-run"]
    with (
        patch("ionbus_build.release.git.verify_remote") as check,
        patch("ionbus_build.release.cli.find_spec", return_value=True),
    ):
        assert run(args) == 0
        monkeypatch.setenv("VIRTUAL_ENV", str(project / "stale"))
        assert run(args) == 1
        assert "Activate" in capsys.readouterr().err
        check.assert_not_called()


def test_remote_only_equivalent_tag(project: Path) -> None:
    bare = remote(project)
    git(bare, "tag", "v1.2.3.0", "HEAD~1")
    cfg = load_config(project)
    plan = plan_tag(cfg, create=True, version="1.2.3")
    for bypass in (False, True):
        with pytest.raises(tags.VersionConflictError, match="v1.2.3.0"):
            verify_remote(cfg, plan.commit, plan=plan, allow_unpushed=bypass)
    assert not git(project, "tag")


@pytest.mark.parametrize("annotated", [True, False])
def test_existing_remote_tag(project: Path, annotated: bool) -> None:
    if annotated:
        git(project, "tag", "-a", "1.0.0", "-m", "release")
    else:
        git(project, "tag", "1.0.0")
    bare = remote(project)
    cfg = load_config(project)
    plan = plan_tag(cfg, create=False)
    assert "reachable" in verify_remote(cfg, plan.commit, plan=plan)
    git(bare, "tag", "-f", "1.0.0", "HEAD~1")
    with pytest.raises(tags.VersionConflictError):
        verify_remote(cfg, plan.commit, plan=plan)


def test_maintenance_remote(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    git(project, "checkout", "-qb", "release/1.x")
    git(project, "commit", "--allow-empty", "-qm", "maintenance")
    git(project, "tag", "1.0.0")
    remote(project)
    with patch("ionbus_build.release.cli.find_spec", return_value=True):
        assert run(["release", "all", "--dry-run", "--any-branch"]) == 0
    assert "HEAD reachable from origin/release/1.x" in capsys.readouterr().out


def test_all_blockers(
    project: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    git(project, "checkout", "-qb", "dev")
    git(project, "tag", "1.2.3")
    (project / "unexpected").touch()
    monkeypatch.setenv("VIRTUAL_ENV", str(project / "wrong"))
    assert run(["release", "build", "--tag", "--dry-run"]) == 1
    out, err = capsys.readouterr()
    for text in (
        "clean Git tree",
        "already tagged",
        "Expected branch",
        "Activate",
    ):
        assert text in err
    assert "SKIP:" in out


def test_dirty_artifact_never_selected(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    configure(project, 'anaconda_user="ionbus"')
    (project / "conda-recipe").mkdir()
    (project / "conda-recipe/meta.yaml").touch()
    (project / ".gitignore").write_text("dist/\n")
    git(project, "add", ".")
    git(project, "commit", "-qm", "recipe")
    git(project, "tag", "1.0.0")
    remote(project)
    local = project / "dist/conda-local/noarch"
    local.mkdir(parents=True)
    (local / "sample-dist-1.0.0-0.conda").touch()
    assert run(["release", "send-conda", "--dry-run"]) == 1
    assert "Expected one saved artifact" in capsys.readouterr().err


def test_prefix_input(project: Path) -> None:
    configure(project, '[tool.ionbus-build.version]\ntag_prefix="v"')
    cfg = load_config(project)
    bare = plan_tag(cfg, create=True, version="1.2.3")
    assert bare == plan_tag(cfg, create=True, version="v1.2.3")
    assert bare.tag == "v1.2.3" and bare.version == "1.2.3"


def test_cli_does_not_hide_bugs(project: Path) -> None:
    for error in (
        TypeError("bug"),
        ModuleNotFoundError(name="ionbus_build.broken"),
    ):
        with (
            patch("ionbus_build.release.cli.load_config", side_effect=error),
            pytest.raises(type(error)),
        ):
            run(["release", "build", "--dry-run"])


def test_merge_warning(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    git(project, "tag", "1.0.0")
    git(project, "checkout", "-qb", "feature")
    git(project, "commit", "--allow-empty", "-qm", "update #major")
    git(project, "checkout", "-q", "main")
    git(project, "merge", "--no-ff", "-qm", "Merge #12", "feature")
    with patch("ionbus_build.release.cli.find_spec", return_value=True):
        assert run(["release", "build", "--tag", "--dry-run"]) == 0
    assert "WARNING: Merge subject" in capsys.readouterr().out


def test_ssh_batch_mode(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for key in ("GIT_SSH", "GIT_SSH_COMMAND"):
        monkeypatch.delenv(key, raising=False)
    cfg = load_config(project)
    with patch("ionbus_build.release.git.subprocess.run") as command:
        command.return_value.returncode = 1
        for expected in ("ssh -o BatchMode=yes", "custom-ssh"):
            with pytest.raises(tags.GitCommandError):
                verify_remote(cfg, "HEAD")
            assert (
                command.call_args.kwargs["env"]["GIT_SSH_COMMAND"] == expected
            )
            monkeypatch.setenv("GIT_SSH_COMMAND", "custom-ssh")


@pytest.mark.parametrize("empty_folders", [False, True])
def test_missing_entry_points(
    project: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    empty_folders: bool,
) -> None:
    git(project, "tag", "1.0.0")
    remote(project)
    tools = project.with_name(project.name + "-tools")
    tools.mkdir()
    for name in ("build", "twine"):
        if empty_folders:
            (tools / name).mkdir()
        monkeypatch.delitem(sys.modules, name, raising=False)
        monkeypatch.delitem(sys.modules, f"{name}.__main__", raising=False)
    monkeypatch.setattr(sys, "path", [str(tools)])
    assert run(["release", "all", "--dry-run"]) == 1
    errors = capsys.readouterr().err
    assert "Missing build module" in errors
    assert "Missing twine module" in errors
