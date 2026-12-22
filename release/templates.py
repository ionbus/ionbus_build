"""Consumer files for ionbus-build init. No external template engine."""

from __future__ import annotations

from ..version import _key


def metadata(
    name: str, module: str, python: str, requirements: bool, conda: bool
) -> str:
    content = f"""# Configure setuptools here. Start with the name and Python support.
# Review CHECK settings. Follow EDIT instructions for the stated task.
# OPTIONAL settings can stay commented out.
[build-system]
requires = ["setuptools>=71", "wheel", "ionbus-build>=0.0.1.0,<2"]
build-backend = "setuptools.build_meta"

[project]
# CHECK The installation name can differ from the import name ({module}).
name = "{name}"
# CHECK Use the oldest Python you support at runtime, including in Conda.
requires-python = "{python}"
# Git supplies the version through setup.py.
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
    if conda or module != name.replace("-", "_"):
        content += "\n[tool.ionbus-build]\n"
    if module != name.replace("-", "_"):
        content += f'import_name = "{module}"\n'
    if conda and name.lower() != name:
        content += f'conda_outputs = ["{name.lower()}"]\n'
    if conda:
        content += """# CHECK These channels supply dependencies, including ionbus-build.
# The upload destination is independent of the download channels.
conda_channels = ["conda-forge", "ionbus"]
# EDIT Before uploading to Anaconda.org, uncomment and set your account.
# anaconda_user = "your-organization"
"""
    return content


def setup(module: str, src: bool) -> str:
    if src:
        discovery = f"""packages=find_packages("src", include=["{module}", "{module}.*"]),
    package_dir={{"": "src"}},"""
        version = f'get_version(version_file="src/{module}/_version.py")'
    else:
        discovery = f"""packages=["{module}"] + [
        f"{module}.{{sub}}" for sub in find_packages(
            exclude=("tests", "tests.*", "build", "build.*", "dist", "dist.*")
        )
    ],
    package_dir={{"{module}": "."}},"""
        version = "get_version()"
    location = f"src/{module}" if src else "the repository root"
    return f"""# Map the source directory to the installed package.
# CHECK Confirm that "import {module}" should load {location}.
# Keep get_version() so artifacts share the version chosen by IonBus Build.
from __future__ import annotations

from ionbus_build.version import get_version
from setuptools import find_packages, setup

setup(
    script_name="setup.py",
    version={version},
    {discovery}
)
"""


def ignores(version_path: str) -> str:
    return f"""# Ignore generated files so repeated builds keep the Git version.
# CHECK The first path must match the version file written by setup.py.
/{version_path}
__pycache__/
*.egg-info/
/build/
/dist/
"""


REQUIREMENTS = """# Add one runtime library per line. Leave empty if none are needed.
# OPTIONAL Example (uncomment only if the package needs requests)
# requests>=2.31
# Keep development tools separate. Review Conda run entries if applicable.
"""


def recipe(name: str, module: str, python: str, deps: list[str]) -> str:
    suggestions = "".join(
        f"    # EDIT Verify the Conda name and version for {dep}\n"
        for dep in deps
    )
    return f"""# Build a pure Python Conda package. Review run dependencies first.
# Review CHECK values. Follow EDIT instructions to supply dependencies.
# The release CLI sets the version automatically for this distribution.
{{% set version = environ["IONBUS_BUILD_VERSION_{_key(name)}"] %}}
package:
  name: {name.lower()}
  version: "{{{{ version }}}}"

source:
  path: ..

build:
  number: 0
  noarch: python
  script: python -m pip install . --no-deps --no-build-isolation

requirements:
  # Tools installed while building the package.
  host:
    - python >=3.11
    - pip
    - setuptools >=71
    - wheel
    - ionbus-build >=0.0.1.0,<2
  # Libraries installed for users. Check Conda names and constraints.
  run:
    # CHECK Match the runtime Python support in pyproject.toml.
    - python {python}
{suggestions}
test:
  imports:
    # CHECK This is the Python import name, not the distribution name.
    - {module}
"""
