"""Release tag checks and read-only remote verification."""

from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass

from packaging.version import Version

from ..tags import (
    _VERSION,
    AlreadyTaggedError,
    GitCommandError,
    InvalidTagError,
    NoPreviousTagError,
    VersionConflictError,
    _git,
    _head_tag,
    _parse,
    _previous_tag,
    next_version_from_git,
)
from .config import Config


@dataclass(frozen=True)
class ReleaseTag:
    commit: str
    previous: str | None
    tag: str
    version: str
    create: bool


def plan_tag(
    config: Config,
    *,
    create: bool,
    version: str | None = None,
    allow_downgrade: bool = False,
) -> ReleaseTag:
    """Resolve a release, keeping Git spelling separate from version order."""
    root = config.root
    prefix = config.policy.tag_prefix
    commit = _git(root, "rev-parse", "HEAD")
    current = _head_tag(root, prefix)
    if allow_downgrade and not version:
        raise ValueError("--allow-downgrade requires --version")
    if not create:
        if version is not None:
            raise ValueError("--version requires --tag")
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
    if version is None:
        version = next_version_from_git(root, policy=config.policy)
    _parse(version, "")
    proposed = Version(version)
    if str(proposed) != version:
        raise InvalidTagError(f"Use canonical version {proposed}")
    tag = prefix + version
    _git(root, "check-ref-format", f"refs/tags/{tag}")
    for existing in _git(root, "tag", "--list").splitlines():
        for spelling in {prefix, "", "v"}:
            bare = existing.removeprefix(spelling)
            if _VERSION.fullmatch(bare) and Version(bare) == proposed:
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
    return ReleaseTag(commit, previous, tag, version, True)


def verify_remote(config: Config, commit: str) -> str:
    """Use a live ref and local commit graph without fetching or pushing."""
    target = f"{config.remote}/{config.branch}"

    def git(*args: str) -> subprocess.CompletedProcess[str]:
        try:
            return subprocess.run(
                ["git", "-C", str(config.root), *args],
                env={
                    **os.environ,
                    "GIT_TERMINAL_PROMPT": "0",
                    "GIT_NO_LAZY_FETCH": "1",
                },
                capture_output=True,
                text=True,
                timeout=20,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise GitCommandError(f"Cannot verify {target}") from exc

    ref = f"refs/heads/{config.branch}"
    result = git("ls-remote", "--heads", "--exit-code", config.remote, ref)
    # Never echo remote diagnostics, which may include credentials.
    if result.returncode:
        raise GitCommandError(f"Cannot verify live branch {target}")
    tip, _, name = result.stdout.strip().partition("\t")
    if (
        name != ref
        or len(tip) not in (40, 64)
        or any(c not in "0123456789abcdef" for c in tip)
    ):
        raise GitCommandError(f"Invalid reply for {target}")
    check = git("merge-base", "--is-ancestor", commit, tip)
    if check.returncode == 1:
        raise GitCommandError(f"HEAD is not reachable from {target}")
    if check.returncode:
        raise GitCommandError(f"Fetch {target} before retrying verification")
    return f"HEAD reachable from {target} ({tip[:12]})"
