"""PEP 517 and PEP 660 hooks for projects using ionbus_build.backend.

Setuptools imports the distribution hook in unrelated builds too. Keep
module imports lightweight and the hook inert outside our own calls.
"""

from __future__ import annotations

import sys
from collections.abc import Callable
from contextvars import ContextVar
from pathlib import Path
from typing import Any

_active: ContextVar[Callable[[Any], None] | None] = ContextVar(
    "ionbus_build_finalize", default=None
)


def finalize_distribution(dist: Any) -> None:
    """Apply the current build's options before setuptools discovers packages."""
    configure = _active.get()
    if configure is not None:
        configure(dist)


def _delegate(name: str) -> Callable[..., Any]:
    """Scope the plugin to one frontend call, even after a build failure."""

    def hook(*args: Any, **kwargs: Any) -> Any:
        if sys.version_info < (3, 11):
            raise RuntimeError(
                "Building packages requires Python 3.11 or later."
            )
        from setuptools import build_meta

        from .files import package_options
        from .release.config import BACKEND, ConfigurationError, load_config
        from .release.layout import package_root
        from .version import get_version

        root = Path.cwd()
        config = load_config(root)
        if not config.use_backend:
            raise ConfigurationError(f'Expected build-backend = "{BACKEND}"')
        module = config.import_name
        base = package_root(root)
        if base is None or (base != Path(".") and base.name != module):
            raise ConfigurationError(
                f"Expected __init__.py at the root or in src/{module}"
            )
        applied = False

        def configure(dist: Any) -> None:
            nonlocal applied
            if Path.cwd() != root:
                return
            # File selection must see the generated module on a fresh clone.
            dist.metadata.version = get_version(base / "_version.py")
            options = package_options(module, base.as_posix())
            dist.cmdclass.update(options.pop("cmdclass"))
            for key, value in options.items():
                setattr(dist, key, value)
            applied = True

        token = _active.set(configure)
        try:
            result = getattr(build_meta, name)(*args, **kwargs)
            # Dependency discovery may finish without running setup.
            if not applied and not name.startswith("get_requires_for_build_"):
                raise ConfigurationError(
                    "Setuptools did not run the IonBus Build plugin. "
                    "Install ionbus-build in the build environment."
                )
            return result
        finally:
            _active.reset(token)

    hook.__name__ = name
    return hook


get_requires_for_build_sdist = _delegate("get_requires_for_build_sdist")
get_requires_for_build_wheel = _delegate("get_requires_for_build_wheel")
get_requires_for_build_editable = _delegate("get_requires_for_build_editable")
prepare_metadata_for_build_wheel = _delegate(
    "prepare_metadata_for_build_wheel"
)
prepare_metadata_for_build_editable = _delegate(
    "prepare_metadata_for_build_editable"
)
build_sdist = _delegate("build_sdist")
build_wheel = _delegate("build_wheel")
build_editable = _delegate("build_editable")
