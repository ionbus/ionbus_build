"""Execute a validated release plan. Never push or remove Git tags."""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from ..tags import IonBusBuildError
from .artifacts import verify_conda, verify_python
from .builds import build_conda, build_python
from .config import Config
from .git import (
    ReleaseTag,
    check_checkout,
    create_tag,
    push_branch,
    verify_remote,
)
from .publish import check_twine, publish


@dataclass(frozen=True)
class Steps:
    building: bool
    sending: bool
    python: bool
    conda: bool

    @classmethod
    def select(cls, mode: str, recipe: bool) -> Steps:
        return cls(
            mode == "all" or mode.startswith("build"),
            mode == "all" or mode.startswith("send"),
            not mode.endswith("-conda"),
            recipe and not mode.endswith("-pip"),
        )


def _digest(path: Path) -> bytes:
    with path.open("rb") as stream:
        digest = sha256()
        while block := stream.read(1024 * 1024):
            digest.update(block)
        return digest.digest()


def execute(
    config: Config,
    plan: ReleaseTag,
    steps: Steps,
    branch: str,
    *,
    allow_dirty: bool,
    allow_unpushed: bool,
    frontend: bool,
    twine: bool,
    push: bool = False,
) -> None:
    version = plan.version
    dist = config.root / "dist"
    if dist.is_symlink() or any(
        (dist / name).is_symlink() for name in ("conda", "conda-local")
    ):
        raise IonBusBuildError("Unexpected symlink in artifact directory")

    def check() -> None:
        check_checkout(config, plan, branch, allow_dirty)

    if plan.create:
        create_tag(config, plan, branch)
    check()
    python = []
    conda = []
    if steps.python:
        if steps.building:
            python = list(build_python(config, version, frontend=frontend))
        else:
            python = list(verify_python(config, version, dist))
        if twine:
            check_twine(python)
        print("Verified Python artifacts:", *python)
    if steps.conda:
        check()
        if steps.building:
            conda = build_conda(config, version, local=allow_dirty)
        else:
            conda = verify_conda(dist / "conda", config, version)
        print("Verified Conda artifacts:", *conda)
    check()
    if steps.sending:
        digests = {path: _digest(path) for path in conda + python}
        # Verify the exact bytes queued for upload after all builds finish.
        if python:
            verify_python(config, version, dist)
        if conda:
            verify_conda(dist / "conda", config, version)

        branch_pending = push

        def recheck() -> None:
            nonlocal branch_pending
            check()
            # publish() calls us after credential checks, before each upload.
            if branch_pending:
                push_branch(config, plan, branch)
                branch_pending = False
                check()
            verify_remote(
                config,
                plan.commit,
                plan=plan,
                branch=branch,
                allow_unpushed=allow_unpushed,
            )
            for path, digest in digests.items():
                if _digest(path) != digest:
                    raise IonBusBuildError(f"Artifact changed: {path.name}")

        publish(conda, python, config.account, recheck)
