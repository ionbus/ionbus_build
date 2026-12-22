"""Select and check release files without importing code from archives."""

from __future__ import annotations

import json
import re
import tarfile
import zipfile
from email.parser import BytesHeaderParser
from pathlib import Path

from packaging.utils import canonicalize_name

from ..tags import IonBusBuildError
from ..version import _key
from .config import Config


class ArtifactError(IonBusBuildError):
    """An archive is absent, ambiguous or inconsistent with the release."""


def python_paths(
    directory: Path, name: str, version: str
) -> tuple[Path, Path]:
    base = f"{_key(name).lower()}-{version}"
    wheel = directory / f"{base}-py3-none-any.whl"
    # Older setuptools versions retained hyphens in sdist names.
    archives = {
        directory / f"{stem}.tar.gz"
        for stem in (
            base,
            f"{name}-{version}",
            f"{canonicalize_name(name)}-{version}",
        )
    }
    matches = [path for path in archives if path.is_file()]
    if len(matches) > 1:
        raise ArtifactError(f"Expected exactly one sdist for {version}")
    return wheel, matches[0] if matches else directory / f"{base}.tar.gz"


def _metadata(data: bytes, config: Config, version: str, label: str) -> None:
    info = BytesHeaderParser().parsebytes(data)
    names = info.get_all("Name", [])
    if (
        len(names) != 1
        or canonicalize_name(str(names[0])) != canonicalize_name(config.name)
        or info.get_all("Version") != [version]
    ):
        raise ArtifactError(
            f"Wrong {label} metadata for {config.name} {version}"
        )


def verify_python(
    config: Config, version: str, directory: Path
) -> tuple[Path, Path]:
    wheel, source = python_paths(directory, config.name, version)
    for path in (wheel, source):
        if not path.is_file() or path.is_symlink():
            raise ArtifactError(f"Missing or unsafe artifact {path}")
    module = config.import_name.replace(".", "/") + "/_version.py"
    try:
        with zipfile.ZipFile(wheel) as archive:
            infos = [
                n
                for n in archive.namelist()
                if n.endswith(".dist-info/METADATA")
            ]
            if len(infos) != 1 or archive.namelist().count(module) != 1:
                raise ArtifactError(
                    f"Expected one METADATA and {module} in {wheel.name}"
                )
            _metadata(archive.read(infos[0]), config, version, "wheel")
            runtime = archive.read(module).decode().strip()
            if not re.fullmatch(
                r"""__version__\s*=\s*(["'])""" + re.escape(version) + r"\1",
                runtime,
            ):
                raise ArtifactError(
                    f"Wrong wheel runtime version in {module}"
                )
        with tarfile.open(source, "r:gz") as tar:
            members = [
                m
                for m in tar
                if m.name.count("/") == 1
                and m.name.endswith("/PKG-INFO")
                and m.isfile()
            ]
            if len(members) != 1:
                raise ArtifactError("Expected one top-level sdist PKG-INFO")
            stream = tar.extractfile(members[0])
            if stream is None:
                raise ArtifactError("Missing sdist metadata")
            _metadata(stream.read(), config, version, "sdist")
    except (
        zipfile.BadZipFile,
        tarfile.TarError,
        EOFError,
        UnicodeError,
    ) as exc:
        raise ArtifactError(f"Invalid Python archive: {exc}") from exc
    return wheel, source


def conda_paths(directory: Path, name: str, version: str) -> list[Path]:
    return [
        p
        for p in directory.glob(f"*/{name}-{version}-*")
        if p.is_file() and p.name.endswith((".conda", ".tar.bz2"))
    ]


def verify_conda(directory: Path, config: Config, version: str) -> list[Path]:
    from conda_package_streaming.package_streaming import stream_conda_info

    paths = []
    for name in config.outputs:
        matches = conda_paths(directory, name, version)
        if len(matches) != 1:
            raise ArtifactError(
                f"Expected one saved artifact for {name} {version}"
            )
        path = matches[0]
        if path.is_symlink() or not path.resolve().is_relative_to(
            directory.resolve()
        ):
            raise ArtifactError(f"Unsafe package path {path}")
        records = []
        try:
            for tar, member in stream_conda_info(str(path)):
                if member.name == "info/index.json" and member.isfile():
                    stream = tar.extractfile(member)
                    if stream is not None:
                        records.append(json.load(stream))
        except Exception as exc:
            # Conda codecs have distinct exceptions for damaged archives.
            raise ArtifactError(
                f"Unreadable Conda package {path.name}"
            ) from exc
        if len(records) != 1 or not isinstance(records[0], dict):
            raise ArtifactError(
                f"Expected one info/index.json in {path.name}"
            )
        info = records[0]
        stem = f"{name}-{version}-{info.get('build')}"
        if (
            info.get("name") != name
            or info.get("version") != version
            or info.get("subdir") != path.parent.name
            or not info.get("build")
            or path.name not in {stem + ".conda", stem + ".tar.bz2"}
        ):
            raise ArtifactError(f"Incorrect Conda identity for {path.name}")
        if config.generated is not None and (
            info["subdir"] != "noarch"
            or info.get("build_number")
            != config.generated.get("build_number", 0)
        ):
            raise ArtifactError(
                f"Incorrect generated Conda build for {path.name}"
            )
        paths.append(path)
    return paths
