"""Consumer files for ionbus-build init. No external template engine."""

from __future__ import annotations

from .config import BACKEND, BACKEND_MINIMUM


def metadata(
    name: str,
    module: str,
    python: str,
    requirements: bool,
    conda: bool,
    readme: str | None,
    use_backend: bool,
) -> str:
    minimum = BACKEND_MINIMUM if conda or use_backend else "1.0.2.0"
    backend = BACKEND if use_backend else "setuptools.build_meta"
    content = f"""# Configure the package name and Python support here.
# Review CHECK settings. Follow EDIT instructions for the stated task.
#   OPTIONAL settings can stay commented out.
[build-system]
requires = ["setuptools>=84", "wheel", "ionbus-build>={minimum},<2"]
build-backend = "{backend}"

[project]
# CHECK The installation name can differ from the import name ({module}).
name = "{name}"
# CHECK Use the oldest Python you support at runtime, including in Conda.
# Builds and editable installs require Python 3.11+. For older supported
# Python versions, publish a compatible wheel so pip can skip the build.
requires-python = "{python}"
{f'readme = "{readme}"' if readme else '# OPTIONAL readme = "README.md"'}
# Git supplies the version at build time.
"""
    if requirements:
        content += """dynamic = ["version", "dependencies"]

# Add runtime dependencies to requirements.txt and commit it.
[tool.setuptools.dynamic]
dependencies = {file = ["requirements.txt"]}
"""
    else:
        content += """dynamic = ["version"]
# OPTIONAL List runtime libraries here if needed.
# dependencies = ["requests>=2.31"]
"""
    content += """
[tool.ionbus-build]
# CHECK Include Python recursively, even without nested __init__.py.
# Paths start at the package directory. Exclusions take priority.
# README*.md files (including README_AI.md) ship by default at every
# level of the package, regardless of case.
# OPTIONAL Change to false to disable automatic README inclusion.
include_readmes = true
# OPTIONAL Include data by suffix or path. Uncomment examples as needed.
# include_extensions = [".md", ".pkl.gz"]
# include_files = ["config/defaults.yaml", "resources/*.json"]
# exclude_directories = ["tests"]
# exclude_files = ["private.py", "notes.md"]

# OPTIONAL Override the import name or the Git release destination.
"""
    prefix = "# " if module == name.replace("-", "_") else ""
    content += f'{prefix}import_name = "{module}"\n'
    content += """# branch = "main"
# remote = "origin"

# OPTIONAL Conda settings. No upload account is set by default.
"""
    if conda:
        content += """# CHECK These channels supply build dependencies.
conda_channels = ["conda-forge", "ionbus"]
# EDIT Before uploading to Anaconda.org, uncomment and set your account.
"""
    else:
        content += """# conda_channels = ["conda-forge", "ionbus"]
# The upload account is independent of the download channels.
"""
    content += """# anaconda_user = "your-organization"

# OPTIONAL Uncomment the table header and the version settings you need.
# Keep these below the other IonBus Build settings.
# [tool.ionbus-build.version]
# tag_prefix = ""  # Use "v" for tags like v1.2.3.
# rules = "standard"  # or "legacy"
# marker_matching = "exact"  # or "prefix"
# unknown_markers = "raise"  # or "ignore"
# ignore_issue_references = true  # Ignore issue numbers like #123.
"""
    if conda:
        content += """
# OPTIONAL Override Python to Conda names or skip a dependency.
# [tool.ionbus-build.conda_names]
# my-package = "my-conda-package"
# pip-only-package = false

# Generate the recipe outside the checkout. Preview with show-recipe.
[tool.ionbus-build.conda]
# source = "checkout"
# build_number = 0
# conda_only = ["git"]  # Extra runtime packages, using Conda names.
# check_version = true
# test_commands = ["python -m unittest discover -s tests"]
# test_source_files = ["tests/*.py"]
"""
    return content


def setup(module: str, src: bool) -> str:
    directory = f"src/{module}" if src else "."
    version = (
        f'get_version(version_file="{directory}/_version.py")'
        if src
        else "get_version()"
    )
    location = f"src/{module}" if src else "the repository root"
    return f"""# Map the source directory to the installed package.
# CHECK Confirm that "import {module}" should load {location}.
# EDIT File selection belongs in pyproject.toml under tool.ionbus-build.
# Keep get_version() so artifacts share the version chosen by IonBus Build.
from __future__ import annotations

from ionbus_build.files import package_options
from ionbus_build.version import get_version
from setuptools import setup

setup(
    script_name="setup.py",
    version={version},
    **package_options("{module}", "{directory}"),
)
"""


def ignores(version_path: str) -> str:
    return f"""# Ignore generated files so repeated builds keep the Git version.
# CHECK The first path must match the version file written during the build.
/{version_path}
__pycache__/
*.egg-info/
/build/
/dist/
"""


INIT = """# Keep submodule imports working before the first build.
try:
    from ._version import __version__
except ModuleNotFoundError as exc:
    if exc.name != f"{__name__}._version":
        raise
    __version__ = "unknown"
"""

VERSION = """# Generated by IonBus Build. Keep this file out of Git.
__version__ = "unknown"
"""

REQUIREMENTS = """# Add one runtime library per line. Commit even if empty.
# Both Python and generated Conda packages use this list.
# OPTIONAL Uncomment only the dependencies you need.
# requests>=2.31
# duckdb>=1.0  # conda: python-duckdb
# some-package>=1.0  # conda: skip
# Example of a Conda-only line (remove the first comment marker)
# # conda-only: another-package>=2
# Keep development and build tools separate.
"""
