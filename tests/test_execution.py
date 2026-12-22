"""Real local tags and archives. All publication clients are simulated."""

from __future__ import annotations

import io
import json
import shutil
import sys
import tarfile
import zipfile
from pathlib import Path
from unittest.mock import patch

import pytest
from conftest import git
from ionbus_build.release import artifacts, builds, publish
from ionbus_build.release.cli import run
from ionbus_build.release.config import load_config
from ionbus_build.release.git import create_tag, plan_tag
from ionbus_build.tags import IonBusBuildError, VersionConflictError


@pytest.fixture
def project(repo: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(repo)
    monkeypatch.setenv("VIRTUAL_ENV", sys.prefix)
    monkeypatch.setenv("TWINE_PASSWORD", "secret-token")
    monkeypatch.setenv("CONDA_SOURCE_SDIST_URL", "stale")
    (repo / ".gitignore").write_text("dist/\n_version.py\n")
    (repo / "pyproject.toml").write_text(
        '[project]\nname="sample-dist"\n[tool.ionbus-build]\n'
        'conda_channels=["conda-forge","ionbus"]\nanaconda_user="ionbus"\n'
    )
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "new project")
    git(repo, "tag", "1.0.0")
    return repo


def recipe(project: Path, names: list[str]) -> None:
    (project / "conda-recipe").mkdir()
    (project / "conda-recipe/meta.yaml").write_text(
        "{{ environ['CONDA_SOURCE_SDIST_URL'] }}"
    )
    with (project / "pyproject.toml").open("a") as stream:
        stream.write("conda_outputs=" + json.dumps(names) + "\n")
    git(project, "add", ".")
    git(project, "commit", "-qm", "build")
    git(project, "tag", "1.0.1")
    remote = project.with_name(project.name + ".git")
    git(project, "clone", "--bare", "-q", str(project), str(remote))
    git(project, "remote", "add", "origin", str(remote))


def tar(path: Path, member: str, content: str) -> None:
    data = content.encode()
    with tarfile.open(
        path, "w:bz2" if path.name.endswith(".bz2") else "w:gz"
    ) as archive:
        info = tarfile.TarInfo(member)
        info.size = len(data)
        archive.addfile(info, io.BytesIO(data))


def python_files(
    root: Path,
    runtime: str = "1.0.1",
    package: str = "sample-dist",
    source: str = "1.0.1",
) -> None:
    dist = root / "dist"
    dist.mkdir(exist_ok=True)
    wheel, sdist = artifacts.python_paths(dist, "sample-dist", "1.0.1")
    with zipfile.ZipFile(wheel, "w") as archive:
        archive.writestr(
            "sample_dist-1.0.1.dist-info/METADATA",
            f"Name: {package}\nVersion: 1.0.1\n",
        )
        archive.writestr(
            "sample_dist/_version.py", f'__version__ = "{runtime}"\n'
        )
    tar(
        sdist,
        "sample_dist-1.0.1/PKG-INFO",
        f"Name: sample-dist\nVersion: {source}\n",
    )


def conda_file(
    root: Path, name: str, build: str = "0", wrong: bool = False
) -> Path:
    path = root / "noarch" / f"{name}-1.0.1-{build}.tar.bz2"
    path.parent.mkdir(parents=True, exist_ok=True)
    tar(
        path,
        "info/index.json",
        json.dumps(
            {
                "name": "other" if wrong else name,
                "version": "1.0.1",
                "build": build,
                "subdir": "noarch",
            }
        ),
    )
    return path


def test_build_tag_and_retry(project: Path) -> None:
    git(project, "commit", "-qm", "new API #minor", "--allow-empty")
    with patch(
        "ionbus_build.release.execute.build_python",
        side_effect=IonBusBuildError("build failed"),
    ):
        assert run(["release", "build-pip", "--tag"]) == 1
    assert git(project, "cat-file", "-t", "1.1.0") == "tag"
    with (
        patch("ionbus_build.release.execute.build_python") as build,
        patch("ionbus_build.release.execute.check_twine"),
    ):
        assert run(["release", "build-pip"]) == 0
        assert build.call_args.args[1] == "1.1.0"


def test_post_tag_failure(project: Path) -> None:
    git(project, "commit", "--allow-empty", "-qm", "change")
    cfg = load_config(project)
    plan = plan_tag(cfg, create=True)
    with (
        patch(
            "ionbus_build.release.git.check_checkout",
            side_effect=VersionConflictError("changed"),
        ),
        pytest.raises(VersionConflictError, match="git tag -d 1.0.1"),
    ):
        create_tag(cfg, plan, "main")
    assert git(project, "tag", "--points-at", "HEAD") == "1.0.1"


@pytest.mark.parametrize("key", ["runtime", "package", "source"])
def test_mismatched_wheel_or_sdist(project: Path, key: str) -> None:
    python_files(project, **{key: "2.0.0"})
    with pytest.raises(artifacts.ArtifactError):
        artifacts.verify_python(
            load_config(project), "1.0.1", project / "dist"
        )


@pytest.mark.parametrize("local", [False, True])
def test_conda_build_stages_verified_outputs(
    project: Path, monkeypatch: pytest.MonkeyPatch, local: bool
) -> None:
    recipe(project, ["base", "extra"])
    python_files(project)
    cfg = load_config(project)
    roots = []
    # A recipe with source.path = .. would see this ignored file.
    stale = Path("dist/stale.py")
    (project / stale).write_text("old build")
    if local:
        (project / "local.py").write_text("unfinished change")

    def fake(command: list[str], cwd: Path, env: dict[str, str]) -> str:
        assert (cwd == project) is local
        assert Path(command[1]) == cwd / cfg.recipe
        assert (cwd / cfg.recipe / "meta.yaml").is_file()
        assert (cwd / "pyproject.toml").is_file()
        assert (cwd / stale).exists() is local
        assert (cwd / "local.py").exists() is local
        assert env["IONBUS_BUILD_VERSION_SAMPLE_DIST"] == "1.0.1"
        assert env["CONDA_SOURCE_SDIST_URL"].endswith(
            "/dist/sample_dist-1.0.1.tar.gz"
        )
        assert "TWINE_PASSWORD" not in env
        assert "--no-anaconda-upload" in command
        root = Path(command[command.index("--croot") + 1])
        roots.append(root)
        if "--output" in command:
            return "\n".join(
                str(root / "noarch" / f"{n}-1.0.1-0.tar.bz2")
                for n in cfg.outputs
            )
        for name in cfg.outputs:
            conda_file(root, name)
        return ""

    monkeypatch.setattr(builds, "_run", fake)
    files = builds.build_conda(cfg, "1.0.1", local=local)
    assert len(roots) == 2 and roots[0] == roots[1] and not roots[0].exists()
    destination = "conda-local" if local else "conda"
    assert files == artifacts.verify_conda(
        project / "dist" / destination, cfg, "1.0.1"
    )


@pytest.mark.parametrize(
    "issue",
    [
        "missing",
        "duplicate",
        "wrong",
        "ok",
        "failed",
        "anonymous",
        "changed",
        "tamper",
    ],
)
def test_send_six_outputs(
    project: Path,
    issue: str,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    names = [
        "base",
        "base-flask",
        "base-dash",
        "base-api",
        "base-robyn",
        "base-all",
    ]
    recipe(project, names)
    python_files(project)
    root = project / "dist/conda"
    for name in names[:-1]:
        conda_file(root, name)
    if issue != "missing":
        conda_file(root, names[-1], wrong=issue == "wrong")
    if issue == "duplicate":
        conda_file(root, names[-1], "1")
    sent = []

    def client(cmd: list[str], **kwargs: object) -> str:
        assert "secret-token" not in str(cmd)
        if "whoami" in cmd:
            return (
                "Anonymous User"
                if issue == "anonymous"
                else "Username: tester\nprivate data"
            )
        if "upload" in cmd:
            sent.append(Path(cmd[-1]).name)
            if issue == "failed" and len(sent) == 2:
                raise IonBusBuildError("network error")
            if issue == "changed":
                (project / "untracked").touch()
            if issue == "tamper":
                next((project / "dist").glob("*.whl")).write_bytes(b"changed")
        return ""

    monkeypatch.setattr(publish, "_quiet", client)
    monkeypatch.setattr(shutil, "which", lambda name: "installed")
    result = run(["release", "send"])
    out, err = capsys.readouterr()
    assert "secret-token" not in out + err and "private data" not in out + err
    if issue == "ok":
        assert result == 0, err
        assert (
            len(sent) == 8
            and sent[-2].endswith(".whl")
            and sent[-1].endswith(".tar.gz")
        )
        assert "git push origin 1.0.1" in out
    else:
        assert result == 1
        if issue in ("failed", "changed", "tamper"):
            assert len(sent) == (2 if issue == "failed" else 1)
            assert (
                "Confirmed uploads: base-1.0.1" in err
                and "outstanding" in err
            )
        else:
            assert not sent


def test_no_token_no_upload(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TWINE_PASSWORD", raising=False)
    with (
        patch("keyring.get_password", return_value=None),
        patch.object(publish, "_quiet") as client,
        pytest.raises(IonBusBuildError, match="Missing PyPI"),
    ):
        publish.publish(
            [Path("conda")], [Path("wheel")], "account", lambda: None
        )
    client.assert_not_called()


def test_release_rejects_other_twine_destinations(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    recipe(project, ["base"])
    python_files(project)
    monkeypatch.setenv("TWINE_REPOSITORY", "testpypi")
    with patch.object(publish, "_quiet") as client:
        assert run(["release", "send-pip"]) == 1
    client.assert_not_called()


def test_keyring_token_stays_out_of_output(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("TWINE_PASSWORD", raising=False)
    monkeypatch.delenv("TWINE_USERNAME", raising=False)
    with patch("keyring.get_password", return_value="sensitive") as lookup:
        env = publish.pypi_environment()
    lookup.assert_called_once_with(publish.PYPI, "__token__")
    assert env["TWINE_PASSWORD"] == "sensitive"
    assert "sensitive" not in capsys.readouterr().out


def test_push_only_release_after_all_uploads(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A same-named branch and other annotated tags must stay local."""
    with (project / "pyproject.toml").open("a") as stream:
        stream.write('remote="upstream"\n')
    git(project, "commit", "-am", "Release #inc")
    remote = project.with_name(project.name + ".git")
    git(project, "clone", "--bare", "-q", str(project), str(remote))
    git(project, "remote", "add", "upstream", str(remote))
    git(project, "branch", "1.0.1")
    git(project, "config", "push.followTags", "true")
    git(project, "tag", "-a", "local-note", "-m", "local", "HEAD~1")
    args = ["release", "all", "--tag", "--push"]
    assert run([*args, "--dry-run"]) == 0
    preview = capsys.readouterr().out
    assert "git push --no-follow-tags upstream refs/tags/1.0.1" in preview
    assert not git(project, "tag", "--list", "1.0.1")
    assert git(remote, "tag") == "1.0.0"
    python_files(project)
    files = artifacts.verify_python(
        load_config(project), "1.0.1", project / "dist"
    )
    uploaded = []

    def client(cmd: list[str], **kwargs: object) -> str:
        if "upload" in cmd:
            assert git(remote, "tag") == "1.0.0"
            uploaded.append(Path(cmd[-1]))
        return ""

    with (
        patch(
            "ionbus_build.release.execute.build_python", return_value=files
        ),
        patch.object(publish, "_quiet", client),
    ):
        assert run(args) == 0
    assert uploaded == list(files)
    assert git(remote, "tag").splitlines() == ["1.0.0", "1.0.1"]
    assert git(remote, "branch", "--list", "1.0.1") == ""
    assert git(remote, "rev-parse", "refs/tags/1.0.1") == git(
        project, "rev-parse", "refs/tags/1.0.1"
    )


@pytest.mark.parametrize("failure", ["upload", "push", "none", "manual"])
def test_push_after_send(
    project: Path, failure: str, capsys: pytest.CaptureFixture[str]
) -> None:
    recipe(project, ["base"])
    remote = project.with_name(project.name + ".git")
    git(remote, "tag", "-d", "1.0.1")
    python_files(project)
    conda_file(project / "dist/conda", "base")
    if failure == "push":
        git(
            project,
            "remote",
            "set-url",
            "--push",
            "origin",
            str(project / "missing"),
        )

    def client(cmd: list[str], **kwargs: object) -> str:
        if "whoami" in cmd:
            return "Username: tester"
        if "upload" in cmd:
            assert git(remote, "tag") == "1.0.0"
            if failure == "upload" and cmd[-1].endswith(".tar.gz"):
                raise IonBusBuildError("last upload failed")
        return ""

    with (
        patch.object(publish, "_quiet", client),
        patch("shutil.which", return_value="installed"),
    ):
        args = ["release", "send"]
        if failure != "manual":
            args.append("--push")
        assert run(args) == int(failure in {"upload", "push"})
    assert git(project, "tag", "--list", "1.0.1") == "1.0.1"
    assert bool(git(remote, "tag", "--list", "1.0.1")) == (failure == "none")
    if failure == "push":
        error = capsys.readouterr().err
        assert "Publication succeeded" in error
        assert (
            "git push --no-follow-tags origin refs/tags/1.0.1:refs/tags/1.0.1"
            in error
        )


def test_no_push_on_build(project: Path) -> None:
    with patch("ionbus_build.release.execute.execute") as execute:
        assert run(["release", "build", "--push"]) == 1
        execute.assert_not_called()


@pytest.mark.parametrize(
    "scenario",
    [
        "send",
        "all",
        "branch_error",
        "upload_error",
        "diverged",
        "unchanged",
        "missing",
        "tag_error",
        "unconfirmed",
        "conflict",
    ],
)
def test_branch_before_publication(
    project: Path, scenario: str, capsys: pytest.CaptureFixture[str]
) -> None:
    """Exercise ordering without invoking git push or upload clients."""
    from subprocess import CompletedProcess

    from ionbus_build.release.config import Config

    parent = git(project, "rev-parse", "HEAD")
    git(project, "commit", "--allow-empty", "-qm", "change #inc")
    commit = git(project, "rev-parse", "HEAD")
    building = scenario == "all"
    if not building:
        git(project, "tag", "1.0.1")
    python_files(project)
    files = artifacts.verify_python(
        load_config(project), "1.0.1", project / "dist"
    )
    events = []
    tip = {"missing": "", "unchanged": commit}.get(scenario, parent)

    def remote(config: Config, *args: str) -> CompletedProcess[str]:
        nonlocal tip
        output = ""
        code = 0
        if args[0] == "ls-remote":
            output = f"{tip}\trefs/heads/main\n" if tip else ""
            if scenario == "conflict":
                output += f"{parent}\trefs/tags/1.0.1\n"
        elif args[0] == "merge-base":
            assert args[1] == "--is-ancestor"
            code = int(scenario == "diverged" or args[2:] == (commit, parent))
        elif args[0] == "push":
            assert args[1:3] == ("--no-follow-tags", "origin")
            if args[3] == f"{commit}:refs/heads/main":
                events.append("branch")
                code = int(scenario == "branch_error")
                if not code and scenario != "unconfirmed":
                    tip = commit
            else:
                assert args[3] == "refs/tags/1.0.1:refs/tags/1.0.1"
                events.append("tag")
                code = int(scenario == "tag_error")
        else:
            pytest.fail(f"Unexpected remote command {args}")
        return CompletedProcess(args, code, output, "")

    def client(cmd: list[str], **kwargs: object) -> str:
        if "upload" in cmd:
            assert tip == commit
            events.append("upload")
            if scenario == "upload_error":
                raise IonBusBuildError("upload failed")
        return ""

    args = ["release", "all", "--tag"] if building else ["release", "send"]
    with (
        patch("ionbus_build.release.git._remote_git", remote),
        patch(
            "ionbus_build.release.execute.build_python", return_value=files
        ),
        patch.object(publish, "_quiet", client),
    ):
        assert run([*args, "--push", "--allow-unpushed", "--dry-run"]) == 1
        if scenario == "send":
            assert run([*args, "--dry-run"]) == 1
        blocked = scenario in {"diverged", "conflict"}
        assert run([*args, "--push", "--dry-run"]) == int(blocked)
        assert not events
        out = capsys.readouterr().out
        if not blocked and scenario != "unchanged":
            assert f"{commit}:refs/heads/main" in out
        assert run([*args, "--push"]) == int(
            scenario not in {"all", "send", "missing", "unchanged"}
        )
    if blocked:
        assert not events
    elif scenario in {"branch_error", "unconfirmed"}:
        assert events == ["branch"]
    elif scenario == "upload_error":
        assert events == ["branch", "upload"]
    else:
        branch = [] if scenario == "unchanged" else ["branch"]
        assert events == [*branch, "upload", "upload", "tag"]
