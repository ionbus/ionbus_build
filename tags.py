"""Pure version calculations and read-only Git discovery for Python 3.9+."""

from __future__ import annotations

import re
import subprocess
import warnings
from dataclasses import dataclass
from enum import Enum
from pathlib import Path


class IonBusBuildError(Exception):
    """Base error for IonBus Build."""


class GitCommandError(IonBusBuildError):
    """Git could not inspect the repository."""


class InvalidTagError(IonBusBuildError, ValueError):
    """Invalid version or unsupported release components."""


class UnknownMarkerError(IonBusBuildError, ValueError):
    """Unrecognized subject marker."""


class VersionConflictError(IonBusBuildError, RuntimeError):
    """Incompatible markers or ambiguous tags."""


class VersionNotFoundError(IonBusBuildError, RuntimeError):
    """No build version could be determined."""


class NoPreviousTagError(IonBusBuildError, RuntimeError):
    """No matching version is reachable."""


class AlreadyTaggedError(IonBusBuildError, RuntimeError):
    """HEAD already has a release tag."""


class VersionRules(str, Enum):
    STANDARD = "standard"
    LEGACY = "legacy"


class MarkerMatching(str, Enum):
    EXACT = "exact"
    PREFIX = "prefix"


class UnknownMarker(str, Enum):
    RAISE = "raise"
    IGNORE = "ignore"


@dataclass(frozen=True)
class VersionPolicy:
    rules: VersionRules = VersionRules.STANDARD
    tag_prefix: str = ""
    marker_matching: MarkerMatching = MarkerMatching.EXACT
    unknown_markers: UnknownMarker = UnknownMarker.RAISE
    ignore_issue_references: bool = True


DEFAULT_POLICY = VersionPolicy()
LEGACY_POLICY = VersionPolicy(
    rules=VersionRules.LEGACY,
    marker_matching=MarkerMatching.PREFIX,
    ignore_issue_references=False,
)

_VERSION = re.compile(r"([0-9]+(?:\.[0-9]+)*)(?:rc([0-9]+))?")
_LEGACY = {
    "major": "major",
    "minor": "minor",
    "inc": "inc",
    "bug": "bugfix",
    "fix": "bugfix",
    "rc": "rc",
    "prod": "prod",
}
_STANDARD = {
    **_LEGACY,
    "bugfix": "bugfix",
    "patch": "bugfix",
    "production": "prod",
    "incremental": "inc",
}
_PARTS = ("major", "minor", "inc", "bugfix")


def _parse(tag: str, prefix: str) -> tuple[tuple[int, ...], int | None]:
    match = _VERSION.fullmatch(tag.removeprefix(prefix))
    if not tag.startswith(prefix) or not match:
        raise InvalidTagError(f"Invalid tag {tag!r} for prefix {prefix!r}")
    return tuple(map(int, match[1].split("."))), (
        int(match[2]) if match[2] else None
    )


def _markers(subject: str, policy: VersionPolicy) -> set[str]:
    legacy = policy.rules == VersionRules.LEGACY
    if legacy:
        subject = re.sub(r"\s+#\d+\s*$", "", subject)
    aliases = _LEGACY if legacy else _STANDARD
    actions: set[str] = set()
    for word in subject.split():
        tokens = re.findall(r"#(\w+)", word.lower())
        found: set[str] = set()
        for token in tokens:
            if policy.ignore_issue_references and token.isdecimal():
                continue
            if policy.marker_matching == MarkerMatching.PREFIX:
                matches = {
                    v for k, v in aliases.items() if token.startswith(k)
                }
            else:
                matches = {aliases[token]} if token in aliases else set()
            if (
                not matches
                and not legacy
                and policy.unknown_markers == UnknownMarker.RAISE
            ):
                raise UnknownMarkerError(f"Unknown tag #{token} found")
            found.update(matches)
        if (
            legacy
            and tokens
            and not found
            and policy.unknown_markers == UnknownMarker.RAISE
        ) and not (
            policy.ignore_issue_references
            and all(t.isdecimal() for t in tokens)
        ):
            raise UnknownMarkerError(f"Unknown tag {word} found")
        actions.update(found)
    return actions


def next_version_from_components(
    release: tuple[int, ...],
    prerelease_number: int | None,
    subject: str,
    *,
    policy: VersionPolicy = DEFAULT_POLICY,
) -> str:
    """Calculate the next bare version from already parsed components."""
    legacy = policy.rules == VersionRules.LEGACY
    if not release or any(type(x) is not int or x < 0 for x in release):
        raise InvalidTagError("Expected nonnegative integer components")
    if prerelease_number is not None and (
        type(prerelease_number) is not int or prerelease_number < 0
    ):
        raise InvalidTagError("Invalid prerelease number")
    if not legacy and len(release) not in (3, 4):
        raise InvalidTagError(
            "Automatic increments require three or four components"
        )
    actions = _markers(subject, policy)
    increments = actions.intersection(_PARTS)
    if len(increments) > 1:
        names = ", ".join("#" + x for x in sorted(increments))
        raise VersionConflictError(f"Conflicting markers: {names}")
    if {"rc", "prod"} <= actions:
        raise VersionConflictError("Cannot combine #rc and #prod")
    if prerelease_number is not None:
        if increments and not legacy:
            raise VersionConflictError(
                "Use an explicit version to leave an RC cycle"
            )
        base = ".".join(map(str, release))
        return base if "prod" in actions else f"{base}rc{prerelease_number+1}"
    if "prod" in actions and not legacy:
        raise VersionConflictError("#prod requires a release candidate")
    index = _PARTS.index(next(iter(increments), "inc"))
    if not legacy and index == 3 and len(release) == 3:
        index = 2
    if index >= len(release):
        raise InvalidTagError(f"Version {list(release)} is too short")
    parts = (
        list(release[:index])
        + [release[index] + 1]
        + [0] * (len(release) - index - 1)
    )
    return ".".join(map(str, parts)) + ("rc1" if "rc" in actions else "")


def next_version(
    previous_version: str,
    subject: str,
    *,
    policy: VersionPolicy = DEFAULT_POLICY,
) -> str:
    """Parse a tag and return the next version without its Git prefix."""
    return next_version_from_components(
        *_parse(previous_version, policy.tag_prefix), subject, policy=policy
    )


def _git(repo: str | Path, *args: str) -> str:
    try:
        return subprocess.check_output(
            ["git", "-C", str(repo), *args], text=True, stderr=subprocess.PIPE
        ).strip()
    except subprocess.CalledProcessError as exc:
        raise GitCommandError(exc.stderr.strip()) from exc
    except OSError as exc:
        raise GitCommandError(str(exc)) from exc


def _head_tag(repo: str | Path, prefix: str) -> str | None:
    tags = [
        tag
        for tag in _git(repo, "tag", "--points-at", "HEAD").splitlines()
        if tag.startswith(prefix)
        and _VERSION.fullmatch(tag.removeprefix(prefix))
    ]
    if len(tags) > 1:
        raise VersionConflictError(f"Multiple release tags on HEAD: {tags}")
    return tags[0] if tags else None


def _previous_tag(repo: str | Path, prefix: str) -> str:
    # Pre-filter reachable names to distinguish exhaustion from Git failure.
    candidates = {
        tag
        for tag in _git(repo, "tag", "--merged", "HEAD").splitlines()
        if tag.startswith(prefix)
        and _VERSION.fullmatch(tag.removeprefix(prefix))
    }
    if not candidates:
        raise NoPreviousTagError("No previous tag found")
    options = ["--match", prefix + "*"] if prefix else []
    while True:
        tag = _git(repo, "describe", "--tags", "--abbrev=0", *options)
        if tag in candidates:
            return tag
        options.extend(["--exclude", tag])


def next_version_from_git(
    repo_dir: str | Path = ".", *, policy: VersionPolicy = DEFAULT_POLICY
) -> str:
    """Read HEAD and the nearest matching tag without changing Git state."""
    if tag := _head_tag(repo_dir, policy.tag_prefix):
        raise AlreadyTaggedError(f"HEAD already tagged {tag}")
    previous = _previous_tag(repo_dir, policy.tag_prefix)
    version, notice = _increment_from_head(repo_dir, previous, policy)
    if notice:
        warnings.warn(notice, stacklevel=2)
    return version


def _increment_from_head(
    repo: str | Path, previous: str, policy: VersionPolicy
) -> tuple[str, str | None]:
    """Reuse the selected tag and let each caller present merge notices."""
    parents, _, subject = _git(
        repo, "log", "-1", "--format=%P%n%s"
    ).partition("\n")
    notice = None
    if len(parents.split()) > 1 and not _markers(subject, policy):
        notice = (
            "Merge subject has no version marker. Using default progression."
        )
    return next_version(previous, subject, policy=policy), notice
