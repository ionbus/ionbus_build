"""Release tags, remote verification and optional post-publication push."""

from __future__ import annotations

import os
import shlex
import subprocess
from dataclasses import dataclass

from packaging.version import Version

from ..tags import (
    _VERSION,
    AlreadyTaggedError,
    GitCommandError,
    InvalidTagError,
    IonBusBuildError,
    NoPreviousTagError,
    VersionConflictError,
    _git,
    _head_tag,
    _increment_from_head,
    _parse,
    _previous_tag,
)
from .config import Config, ConfigurationError


@dataclass(frozen=True)
class ReleaseTag:
    commit: str
    previous: str | None
    tag: str
    version: str
    create: bool
    notice: str | None = None


def plan_tag(
    config: Config,
    *,
    create: bool,
    version: str | None = None,
    allow_downgrade: bool = False,
    commit: str | None = None,
) -> ReleaseTag:
    """Resolve a release, keeping Git spelling separate from version order."""
    root = config.root
    prefix = config.policy.tag_prefix
    commit = commit or _git(root, "rev-parse", "HEAD")
    current = _head_tag(root, prefix)
    if allow_downgrade and not version:
        raise ConfigurationError("--allow-downgrade requires --version")
    if not create:
        if version is not None:
            raise ConfigurationError("--version requires --tag")
        if not current:
            raise NoPreviousTagError("No release tag on HEAD. Use --tag.")
        return ReleaseTag(
            commit, current, current, current.removeprefix(prefix), False
        )
    if current:
        raise AlreadyTaggedError(
            f"HEAD already tagged {current}. Omit --tag."
        )
    try:
        previous = _previous_tag(root, prefix)
    except NoPreviousTagError as exc:
        if version is None:
            raise NoPreviousTagError(
                "First release requires --tag --version X"
            ) from exc
        previous = None
    notice = None
    if version is None:
        assert previous is not None
        version, notice = _increment_from_head(root, previous, config.policy)
    elif not _VERSION.fullmatch(version):
        version = version.removeprefix(prefix)
    _parse(version, "")
    proposed = Version(version)
    if str(proposed) != version:
        raise InvalidTagError(f"Use canonical version {proposed}")
    tag = prefix + version
    _git(root, "check-ref-format", f"refs/tags/{tag}")
    for existing in _git(root, "tag", "--list").splitlines():
        if _equivalent(existing, prefix, proposed):
            raise VersionConflictError(
                f"Equivalent release already exists: {existing}"
            )
    if (
        previous
        and proposed < Version(previous.removeprefix(prefix))
        and not allow_downgrade
    ):
        raise VersionConflictError(
            f"Downgrade from {previous} requires --version "
            "and --allow-downgrade"
        )
    return ReleaseTag(commit, previous, tag, version, True, notice)


def _equivalent(existing: str, prefix: str, proposed: Version) -> bool:
    for spelling in {prefix, "", "v"}:
        bare = existing.removeprefix(spelling)
        if _VERSION.fullmatch(bare) and Version(bare) == proposed:
            return True
    return False


def _remote_git(
    config: Config, *args: str
) -> subprocess.CompletedProcess[str]:
    """Avoid prompts and never include remote diagnostics in errors."""
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_NO_LAZY_FETCH": "1"}
    if "GIT_SSH_COMMAND" not in env and "GIT_SSH" not in env:
        env["GIT_SSH_COMMAND"] = "ssh -o BatchMode=yes"
    try:
        return subprocess.run(
            ["git", "-C", str(config.root), *args],
            env=env,
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise GitCommandError(f"Cannot verify {config.remote}") from exc


def _check_remote_tags(
    config: Config, refs: dict[str, str], plan: ReleaseTag
) -> None:
    proposed = Version(plan.version)
    for ref, oid in refs.items():
        if not ref.startswith("refs/tags/") or ref.endswith("^{}"):
            continue
        name = ref.removeprefix("refs/tags/")
        if not _equivalent(name, config.policy.tag_prefix, proposed):
            continue
        # ls-remote emits a second, peeled entry for annotated tags.
        target = refs.get(ref + "^{}", oid)
        if not plan.create and name == plan.tag and target == plan.commit:
            continue
        raise VersionConflictError(
            f"Equivalent remote release already exists: {name}"
        )


def _remote_tip(
    config: Config, branch: str, plan: ReleaseTag | None
) -> str | None:
    """Check tag conflicts and read the live tip without fetching."""
    target = f"{config.remote}/{branch}"
    ref = f"refs/heads/{branch}"
    result = _remote_git(
        config, "ls-remote", config.remote, ref, "refs/tags/*"
    )
    if result.returncode:
        raise GitCommandError(
            f"Cannot verify live branch or tags on {target}"
        )
    refs = {}
    for line in result.stdout.splitlines():
        oid, _, name = line.partition("\t")
        if (
            not name
            or len(oid) not in (40, 64)
            or any(c not in "0123456789abcdef" for c in oid)
        ):
            raise GitCommandError(f"Invalid reply for {target}")
        refs[name] = oid
    if plan:
        _check_remote_tags(config, refs, plan)
    return refs.get(ref)


def branch_push_args(
    config: Config, plan: ReleaseTag, branch: str
) -> tuple[str, ...]:
    """Pin the source to the verified commit and update only its branch."""
    if not branch:
        raise GitCommandError("Cannot push from detached HEAD")
    tip = _remote_tip(config, branch, plan)
    if tip == plan.commit:
        return ()
    if tip:
        check = _remote_git(
            config, "merge-base", "--is-ancestor", tip, plan.commit
        )
        if check.returncode == 1:
            raise GitCommandError(
                f"Cannot fast-forward {config.remote}/{branch}. "
                "Reconcile the branch before publishing."
            )
        if check.returncode:
            raise GitCommandError(f"Fetch {config.remote}/{branch} and retry")
    return (
        "push",
        "--no-follow-tags",
        config.remote,
        f"{plan.commit}:refs/heads/{branch}",
    )


def push_branch(config: Config, plan: ReleaseTag, branch: str) -> None:
    """Replan after the build. Git rejects a concurrent non-fast-forward."""
    args = branch_push_args(config, plan, branch)
    if args:
        check_checkout(config, plan, branch, False)
        if _remote_git(config, *args).returncode:
            raise GitCommandError(
                f"Could not push {config.remote}/{branch}. "
                "No packages uploaded. Check the remote and retry."
            )
        print(f"Pushed {plan.commit[:12]} to {config.remote}/{branch}")


def verify_remote(
    config: Config,
    commit: str,
    *,
    plan: ReleaseTag | None = None,
    branch: str | None = None,
    allow_unpushed: bool = False,
) -> str:
    """Check live tag collisions even when branch reachability is waived."""
    branch = config.branch if branch is None else branch
    if not branch and not allow_unpushed:
        raise GitCommandError("Detached HEAD has no remote branch to verify")
    target = f"{config.remote}/{branch}"
    tip = _remote_tip(config, branch, plan)
    if allow_unpushed:
        return "Remote tags checked. Branch ancestry bypassed."
    if not tip:
        raise GitCommandError(f"Cannot verify live branch {target}")
    check = _remote_git(config, "merge-base", "--is-ancestor", commit, tip)
    if check.returncode == 1:
        raise GitCommandError(f"HEAD is not reachable from {target}")
    if check.returncode:
        raise GitCommandError(f"Fetch {target} before retrying verification")
    return f"HEAD reachable from {target} ({tip[:12]})"


def check_checkout(
    config: Config, plan: ReleaseTag, branch: str, allow_dirty: bool
) -> None:
    """Reject changes between planning, building and uploading."""
    root = config.root
    if (
        _git(root, "rev-parse", "HEAD") != plan.commit
        or _git(root, "branch", "--show-current") != branch
    ):
        raise VersionConflictError("Branch or HEAD changed during release")
    if not allow_dirty and _git(
        root, "--no-optional-locks", "status", "--porcelain"
    ):
        raise VersionConflictError("Release requires a clean Git tree")
    if _head_tag(root, config.policy.tag_prefix) != plan.tag:
        raise VersionConflictError(f"Expected release tag {plan.tag} on HEAD")


def create_tag(config: Config, plan: ReleaseTag, branch: str) -> None:
    """Create an annotated local tag only for the validated commit."""
    root = config.root
    if _git(root, "rev-parse", "HEAD") != plan.commit or _git(
        root, "status", "--porcelain"
    ):
        raise VersionConflictError("Checkout changed before tagging")
    if _git(root, "branch", "--show-current") != branch or _head_tag(
        root, config.policy.tag_prefix
    ):
        raise VersionConflictError("Branch or tags changed before tagging")
    _git(
        root, "tag", "-a", plan.tag, "-m", f"auto-tag {plan.tag}", plan.commit
    )
    try:
        check_checkout(config, plan, branch, False)
    except IonBusBuildError as exc:
        raise VersionConflictError(
            f"{exc}. Created local tag {plan.tag}. Inspect it "
            f"before manual recovery: git tag -d {plan.tag}"
        ) from exc
    print(f"Created local tag {plan.tag}")


def _push_args(config: Config, plan: ReleaseTag) -> tuple[str, ...]:
    # Avoid both a same-named branch and any configured push.followTags.
    ref = f"refs/tags/{plan.tag}"
    return "push", "--no-follow-tags", config.remote, f"{ref}:{ref}"


def push_command(config: Config, plan: ReleaseTag) -> str:
    """Use the same refspec for the preview, execution and recovery."""
    return shlex.join(["git", *_push_args(config, plan)])


def push_tag(
    config: Config, plan: ReleaseTag, branch: str, *, allow_unpushed: bool
) -> None:
    """Push the verified release tag only after successful publication."""
    try:
        check_checkout(config, plan, branch, False)
        verify_remote(
            config,
            plan.commit,
            plan=plan,
            branch=branch,
            allow_unpushed=allow_unpushed,
        )
        result = _remote_git(config, *_push_args(config, plan))
        if result.returncode:
            raise GitCommandError(
                f"Git push exited with status {result.returncode}"
            )
    except (IonBusBuildError, OSError) as exc:
        raise GitCommandError(
            f"Publication succeeded but the tag push was not confirmed. {exc}. "
            f"Check the remote and retry only the push: "
            f"{push_command(config, plan)}"
        ) from exc
    print(f"Published and pushed tag {plan.tag} to {config.remote}")
