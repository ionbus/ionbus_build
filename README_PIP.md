# IonBus Build

Build and publish a Python project to PyPI and Conda with one command.
IonBus Build derives a shared version from Git, checks the wheel, source
archive and Conda packages, and uploads them to the requested destinations.
Without a Conda recipe, it builds Python distributions only.

Start with the [setup checklist](https://github.com/ionbus/ionbus_build/blob/main/README_SETUP.md#minimum-setup-checklist).
New projects use `pyproject.toml` as the single source of truth for pip
and generated Conda dependencies. Run `ionbus-build dependencies` to
preview a pip install command and `ionbus-build show-recipe` to inspect
[Conda overrides](https://github.com/ionbus/ionbus_build/blob/main/README_SETUP.md#conda-overrides).
Existing file-based projects remain supported.

## Installation

For building and publishing to both Conda and PyPI, we recommend the
Conda release package on Python 3.11+.

```bash
conda install -c conda-forge -c ionbus ionbus-build-release
```

For Python builds and PyPI uploads with pip, install Git and your
project's build requirements, then run

```bash
python -m pip install "ionbus-build[release]"
```

The pip extra includes `build` and `twine`. Its `conda-package-streaming`
dependency verifies archives. For Conda builds, get
[conda-build](https://docs.conda.io/projects/conda-build/en/stable/install-conda-build.html)
through Conda or Pixi. For Anaconda.org uploads,
[anaconda-client](https://pypi.org/project/anaconda-client/) is also
available separately on PyPI. The Conda release package includes both.

For just the version and tag APIs, use
`conda install -c conda-forge -c ionbus ionbus-build` or
`python -m pip install ionbus-build`. See the
[release setup](https://github.com/ionbus/ionbus_build/blob/main/README_SETUP.md#installation)
for Pixi and publishing credentials.

## Check an existing project or start a new one

Run `ionbus-build check` from the repository root. To preview missing
setup files for a pure Python package, supply its minimum runtime version.

```bash
ionbus-build init --requires-python ">=3.9" --conda --dry-run
```

Omit `--dry-run` to create missing files. Existing files stay unchanged.
Use `ionbus-build check --files` to preview Python files in all subdirectories
and any data selected in `pyproject.toml`. The package includes
`README*.md` files recursively by default, including `README_AI.md`.
Set `include_readmes = false` under `[tool.ionbus-build]` to opt out.
Python tests ship by default.
Set `exclude_directories = ["tests"]` under `[tool.ionbus-build]` to
omit them from both distributions. Keep `_version.py` ignored and
track the setup inputs, including the selected README.
Review [setup options and exit codes](https://github.com/ionbus/ionbus_build/blob/main/README_SETUP.md#check-or-create-packaging-files)
before publishing.

## Add it to your build

Use Python 3.11+ for builds, including source and editable installs.
If your project supports Python 3.9 or 3.10, keep that runtime minimum
in `requires-python` and publish a compatible wheel for those users.

Merge these settings into your project's
`pyproject.toml`, keeping its name and other build requirements. Remove
any fixed `version` when you make it dynamic.

```toml
[build-system]
requires = ["setuptools>=84", "wheel", "ionbus-build>=1.1.0.0,<2"]
build-backend = "ionbus_build.backend"

[project]
name = "example-tools"
dynamic = ["version"]
```

IonBus repositories double as importable Git submodules. Their root
contains `__init__.py` and the package modules. The backend supplies
the root mapping and writes `_version.py`. Keep `setup.py`, `setup.cfg`
and `MANIFEST.in` out of the checkout when using this backend.
Existing projects using `setuptools.build_meta` can keep their scripts.
[Review migration steps](https://github.com/ionbus/ionbus_build/blob/main/README_SETUP.md#migrating-an-existing-setuppy)
before switching. Keep the license file in Git.

Commit these entries in `.gitignore` before the first import or build.
Untracked build files can otherwise cause a dirty development version.

```gitignore
/_version.py
__pycache__/
*.egg-info/
/build/
/dist/
```

Run `python -m build` from the repository root with the `build` frontend
installed. A clean checkout tagged `1.2.3` builds as `1.2.3`. One commit
later the build gets a version such as `1.2.4.dev1+gabc123`. Local edits
add `.dirty` to development versions.

An unbuilt submodule must import without `_version.py`. The
[setup guide](https://github.com/ionbus/ionbus_build/blob/main/README_SETUP.md#2-supply-the-version-to-setuptools)
shows how to expose `__version__` with an `"unknown"` fallback.
The backend also supports one package under `src/`.

## Calculate the next tag

Install `ionbus-build` to use the standalone tag API on Python 3.9+.
This calculation reads no files and creates no tags.

```python
from ionbus_build.tags import next_version

assert next_version("1.2.3.4", "Fix rounding #bugfix") == "1.2.3.5"
```

## Preview a release

Release automation requires Python 3.11+. Version 0.1.0.0 added `--push`.
Run `ionbus-build release build --tag --dry-run` to preview a release.
Omit `--dry-run` to create the local tag and build packages. The separate
`send` command publishes verified files. Add `--push` to `send` or `all`
to push the release branch before uploading and the release tag after all
requested uploads succeed. Versions through 1.0.0.0 only push the tag.
When a Conda recipe exists, `all` includes Conda. Use `build-pip` and
`send-pip` for a PyPI-only release.

Preview the full workflow with `ionbus-build release all --tag --push --dry-run`.
See [Build and publish](https://github.com/ionbus/ionbus_build/blob/main/README_RELEASE.md#build-and-publish)
for manual pushes and recovery after a failed upload or tag push.

See the [release guide](https://github.com/ionbus/ionbus_build/blob/main/README_RELEASE.md)
for first builds, prefixed tags, Conda and release previews.
