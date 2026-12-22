"""Bootstrap directly from this checkout, even inside a renamed sdist."""

from __future__ import annotations

import sys
from importlib import import_module
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

from setuptools import setup

root = Path(__file__).resolve().parent
spec = spec_from_file_location(
    "ionbus_build",
    root / "__init__.py",
    submodule_search_locations=[str(root)],
)
if spec is None or spec.loader is None:
    raise ImportError("Cannot load local ionbus_build")
sys.modules["ionbus_build"] = module_from_spec(spec)
get_version = import_module("ionbus_build.version").get_version
package_options = import_module("ionbus_build.files").package_options

setup(
    script_name="setup.py",
    version=get_version(project_root=root),
    **package_options("ionbus_build"),
)
