"""Credential preflight and ordered publication of verified files."""

from __future__ import annotations

import os
import re
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

from ..tags import IonBusBuildError

PYPI = "https://upload.pypi.org/legacy/"
ANACONDA = ("anaconda", "-s", "anaconda.org")


def _quiet(
    command: list[str],
    *,
    env: dict[str, str] | None = None,
    timeout: int = 60,
) -> str:
    # whoami and upload clients can include private data in either stream.
    try:
        result = subprocess.run(
            command,
            stdin=subprocess.DEVNULL,
            check=False,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            errors="replace",
            env=env,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as exc:
        raise IonBusBuildError(f"{command[0]} timed out") from exc
    if result.returncode:
        raise IonBusBuildError(
            f"{command[0]} {command[3]} failed with status {result.returncode}"
        )
    return result.stdout


def pypi_environment() -> dict[str, str]:
    user = os.environ.get("TWINE_USERNAME") or "__token__"
    password = os.environ.get("TWINE_PASSWORD")
    source = "TWINE_PASSWORD"
    if not password:
        source = "keyring"
        try:
            import keyring

            password = keyring.get_password(PYPI, user)
        except Exception as exc:
            raise IonBusBuildError(
                "Cannot read PyPI keyring. Set TWINE_PASSWORD."
            ) from exc
    if not password:
        raise IonBusBuildError(
            "Missing PyPI credentials. Set TWINE_PASSWORD or configure keyring."
        )
    print(
        f"PyPI credential found via {source}. Upload authorization unverified."
    )
    env = os.environ.copy()
    for key in ("TWINE_REPOSITORY", "TWINE_REPOSITORY_URL"):
        env.pop(key, None)
    env.update(TWINE_USERNAME=user, TWINE_PASSWORD=password)
    return env


def check_anaconda(account: str) -> None:
    result = _quiet([*ANACONDA, "whoami"])
    match = re.search(r"(?im)^\s*Username:\s*([\w.-]+)\s*$", result)
    if not match:
        raise IonBusBuildError("Cannot confirm Anaconda.org login")
    print(
        f"Anaconda.org login {match[1]}, target {account}. "
        "Upload authorization unverified."
    )


def check_twine(files: list[Path]) -> None:
    _quiet([sys.executable, "-I", "-m", "twine", "check", *map(str, files)])


def publish(
    conda: list[Path],
    python: list[Path],
    account: str | None,
    recheck: Callable[[], None],
) -> None:
    """Finish all checks before the first irreversible operation."""
    env = pypi_environment() if python else None
    if conda:
        if not account:
            raise IonBusBuildError("Missing Anaconda account")
        check_anaconda(account)
    pending = conda + python
    done = []
    try:
        while pending:
            path = pending[0]
            recheck()
            print(f"Uploading {path.name}", flush=True)
            if path in conda:
                _quiet(
                    [*ANACONDA, "upload", "-u", str(account), str(path)],
                    timeout=900,
                )
            else:
                _quiet(
                    [
                        sys.executable,
                        "-I",
                        "-m",
                        "twine",
                        "upload",
                        "--non-interactive",
                        "--repository-url",
                        PYPI,
                        str(path),
                    ],
                    env=env,
                    timeout=900,
                )
            done.append(pending.pop(0).name)
    except (IonBusBuildError, OSError, KeyboardInterrupt):
        print(
            "Confirmed uploads:", ", ".join(done) or "none", file=sys.stderr
        )
        print(
            "Unconfirmed or outstanding:",
            ", ".join(p.name for p in pending),
            file=sys.stderr,
        )
        print(
            "Check both services before retrying send-conda or send-pip.",
            file=sys.stderr,
        )
        raise
