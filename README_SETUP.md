# Package setup

[Quick start](README.md#quick-start) · [Release guide](README_RELEASE.md)

- [Generate or check packaging files](#check-or-create-packaging-files)
- [Select files and configure IonBus Build](#choose-installed-files)
- [Set up setuptools manually](#minimum-setup-checklist)
- [Share runtime dependencies](#where-runtime-dependencies-go)
- [Configure a Conda recipe](#conda-source-files)

## Installation

In a Python 3.11+ environment, install the Conda
release package. It includes `ionbus-build`, Git, and the tools to build,
verify and publish packages to Conda and PyPI.

```bash
conda install -c conda-forge -c ionbus ionbus-build-release
```

With the `conda-forge` and `ionbus` channels configured in Pixi, run
`pixi add ionbus-build-release`. Install any additional build dependencies
specific to your project and set up [publishing credentials](README_RELEASE.md#build-and-publish).

| What you need | Package to install |
| --- | --- |
| Build and publish to both Conda and PyPI (recommended) | `ionbus-build-release` via Conda or Pixi |
| Build wheels and source archives and publish to PyPI | [`ionbus-build[release]` via pip](#alternative-setup) |
| Use the version and tag APIs, including through IonBus Utils | `ionbus-build` via Conda or pip |

All three provide the `ionbus-build` command. Only the Conda release
package installs both sets of publishing tools.

### Alternative setup

For Python and PyPI releases in a pip-managed environment, install Git
and your project's build requirements, then run

```bash
python -m pip install "ionbus-build[release]"
```

This extra installs `build`, `twine`, `packaging`, `keyring` and
`conda-package-streaming`. The last library reads Conda archives for
verification. Building and uploading Conda packages require separate tools.

| Task | Tool | How to get it |
| --- | --- | --- |
| Build Conda packages | `conda-build` | Use [Conda or Pixi](#installation). The [PyPI release](https://pypi.org/project/conda-build/) was withdrawn. |
| Upload to Anaconda.org | `anaconda-client` | Included in the Conda release package and [available separately on PyPI](https://pypi.org/project/anaconda-client/). |

Pip cannot resolve packages from Conda channels. If you already installed
the pip extra in a Conda environment, you can add both tools with
`conda install -c conda-forge conda-build anaconda-client`.

When a project has a Conda recipe, `all` includes Conda. To publish only
to PyPI, use `build-pip` followed by `send-pip`. Without a recipe, `all`
automatically skips Conda.

### Run from a checkout

With the required build tools installed, run
`python /path/to/ionbus_build check` from the consuming repository.
Substitute `python /path/to/ionbus_build` for `ionbus-build` in other
commands. Generated packages still need the helper in the build environment.

## Check or create packaging files

From the project root, start with a read-only inspection.

```bash
ionbus-build check
```

Start in an empty Git repository or an existing package. For a flat package,
the directory must match the Python import name, such as `example_tools/`.
The distribution can be called `example-tools`. Supply your runtime minimum
and omit `--conda` for a Python-only project.

```bash
ionbus-build init --requires-python ">=3.9" --conda --diff
ionbus-build init --requires-python ">=3.9" --conda
ionbus-build check --files
```

`init` creates only missing files. It never overwrites your work, imports
your project, stages files, creates tags or publishes. Review `CHECK`
comments for detected values, `EDIT` for decisions you must make and
`OPTIONAL` for examples. Review and commit the files yourself.

| Option | When to use it |
| --- | --- |
| `--diff` | Preview new files and simple suggested changes to build requirements, channels or ignore rules. Both commands stay read-only. |
| `--requires-python ">=3.9"` | Supply your actual runtime minimum when creating `pyproject.toml`. An optional upper bound such as `">=3.9,<4"` is supported. |
| `--name example-tools` | Override the inferred distribution name when no project name is configured. |
| `--import-name example_tools` | Specify the Python import name if it differs from the default. |
| `--no-requirements-file` | Opt into inline dependencies when generating new metadata. The default creates or reuses `requirements.txt`. |
| `--files` | Show the selected package files, reasons and untracked inputs. |
| `--dry-run` | Preview `init` without writing. Adding `--diff` implies this automatically. |
| `--conda` | Include a pure Python recipe. Existing recipes are checked automatically. |

Supported layouts are a package at the repository root and a single
`src/<package>/__init__.py`. For other layouts use the manual guide.
The commands inspect source text and metadata. They cannot verify arbitrary
Python logic or evaluate Jinja templates. Always [test the build](#3-build-and-verify).

For an empty repository, `init` creates `__init__.py` with a fallback for
an unbuilt checkout. It also creates a missing `_version.py` placeholder.
Every build writes the resolved version. Keep the placeholder out of Git.
The checker uses Git's ignore rules and reports missing tracked inputs.
A tracked `requirements.txt` works even if your personal rules ignore
`*.txt`. Review the tracking reminders before expecting a fresh clone to pass.

The generated metadata prefers `README_PIP.md`, then `README.md`, and
otherwise leaves a commented example. Both builds need the selected file.
PyPI displays it as the long description. Edit the Conda recipe's `about`
section separately for its summary, homepage and license.

### Choose installed files

The generated `setup.py` calls `package_options`. It includes Python
files recursively, even under helpers, examples, tests and benchmarks
without an `__init__.py`. **Markdown READMEs ship by default** anywhere
under the package root. Matching is case-insensitive and includes
`README.md`, `README_AI.md`, `README_blah.md` and `docs/readme.MD`.

Generated projects show `include_readmes = true` explicitly. Change it
to `false` to disable automatic inclusion. Explicit selections still
work. For example, set `include_files = ["README_AI.md"]` to keep just
the agent guide. To omit a single README instead, leave automatic
inclusion enabled and use `exclude_files = ["README_blah.md"]`.

The project description selected by `[project].readme` remains in
package metadata. Setuptools can still include build inputs such as
the project README in the source archive.

**Complete IonBus Build configuration example**

This example shows every supported setting for `example-tools`. Merge
the settings you need into the existing tables in `pyproject.toml`.
The four file lists are empty by default. The values below illustrate
how to customize them. The upload account stays unset until you choose one.

```toml
[tool.ionbus-build]
include_readmes = true
include_extensions = [".json", ".pkl.gz"]
include_files = ["config/defaults.yaml", "resources/*.csv"]
exclude_directories = ["tests", "scratch"]
exclude_files = ["internal.py", "docs/notes.md"]

import_name = "example_tools"
branch = "main"
remote = "origin"

conda_recipe = "conda-recipe"
conda_channels = ["conda-forge", "ionbus"]
conda_outputs = ["example-tools"]
# anaconda_user = "your-organization"

[tool.ionbus-build.version]
tag_prefix = ""                 # Use "v" for v1.2.3.
rules = "standard"              # or "legacy"
marker_matching = "exact"       # or "prefix"
unknown_markers = "raise"       # or "ignore"
ignore_issue_references = true  # Ignore issue numbers like #123.
```

Tests under the package root are included by default. The example above
excludes every directory named `tests` from both the wheel and the source
archive. Remove `"tests"` from the list to ship them again.

Paths start at the package root. A directory name matches at any depth.
Exclusions override inclusions. The root initializer and generated version
are required. The root build script, hidden directories, symlinks, caches,
build outputs, egg metadata, `venv` and `node_modules` are skipped.
`check --files` previews the installed package. Source archives also need
build inputs. A custom setup script can choose different files, so inspect
its wheel. Production builds use a tracked export.

Both `check` and `init` flag an existing `MANIFEST.in` for review and leave
it untouched. Setuptools can add or remove source files through that file.
Compare the source archive and a wheel built from it with `check --files`.
Move package selection rules into `[tool.ionbus-build]` and verify that
source-only build inputs are still present before removing the manifest.

**Exit codes.** `0` means no outstanding setup checks, `1` means missing
files or manual review (including files a preview would create), and `2`
means invalid input or an error. Git and upload reminders are informational.
Run `check` again after editing. It is independent of release preflight.

## Minimum setup checklist

For an existing setuptools project, start with Git and Python 3.11+.
You can build a wheel and source archive locally without a Conda recipe
or publishing credentials.

1. **Declare the build tools.** In [`pyproject.toml`](#1-declare-the-build-dependency),
   add `ionbus-build` to `[build-system].requires` and make `version` dynamic.
2. **List runtime dependencies** in
   [`requirements.txt`](#where-runtime-dependencies-go). An empty file is fine.
3. **Connect setuptools.** In [`setup.py`](#2-supply-the-version-to-setuptools),
   call `get_version()` and map your package directory. Commit the ignore
   rules and any files referenced by the build. For a Git submodule,
   handle a missing `_version.py` in `__init__.py`.
4. **[Build and verify](#3-build-and-verify).** Run `python -m build` from
   a checkout with a reachable version tag. For a project with no tags,
   use the first-build example below. Check the files in `dist/`.
5. **Add Conda if needed.** Commit a [recipe](#conda-source-files) and
   configure the channels and upload account. With a release tag on HEAD,
   run `ionbus-build release build` to build both formats without uploading.
6. **Preview and publish** using the [Quick start](README.md#quick-start) when
   you're ready to release.

### Which files do I need?

| File | What you supply |
| --- | --- |
| `pyproject.toml` | Package name, build tools, supported Python versions and runtime dependencies or a pointer to a requirements file. |
| `setup.py` | The package directory mapping and the call to `get_version()`. |
| `requirements.txt` | Default list of runtime dependencies when [configured in setuptools](#where-runtime-dependencies-go). |
| `conda-recipe/meta.yaml` | For Conda only. Put build tools under `host` and libraries users need under `run`. |
| `.gitignore` | Generated files and directories to exclude from Git. |

Generated projects declare runtime dependencies once. Setuptools reads
the list for Python metadata and the CLI passes the translated list to the
generated Conda recipe during rendering and building. Existing hand-written
recipes keep their own rules.

Commit any additional files referenced by your configuration, such as
`README_PIP.md`. The examples below use the IonBus repository layout.
See the [setup command design](ionbus_build_design.md#project-setup-commands)
for how existing files are handled.

## Add it to a setuptools project

Use Python 3.11 or later for builds and release previews, including
pip-only builds. Installing from a source distribution or running
`pip install -e .` also runs the build code. Pip's build isolation uses
the Python interpreter that invoked pip.

Set `requires-python` to the oldest Python your package supports at
runtime. For example, a project supporting Python 3.9 can publish a
pure Python wheel built with 3.11. Users on 3.9 and 3.10 need a compatible
wheel when installing with pip. To prevent a fallback to a source build,
use `python -m pip install --only-binary=example-tools example-tools`.

The standalone tag API supports Python 3.9 and later.
On Python 3.9 and 3.10 the CLI reports the 3.11 minimum and exits.

IonBus packages support two ways to use the same code. You can install
a wheel or check out the repository as a Git submodule and import it
directly. The repository root is the Python package, with no `src/`
directory. For the distribution `example-tools` the layout looks like this.

```text
parent_project/
    example_tools/       # Git submodule and package root
        __init__.py
        helpers.py
        pyproject.toml
        setup.py
        .gitignore
        requirements.txt  # shared runtime dependencies
        README.md
        README_PIP.md
```

With `parent_project` on Python's import path and runtime dependencies
installed, `import example_tools` works before any build. Run the build
commands below from `example_tools/`.

### 1. Declare the build dependency

Merge these settings into `pyproject.toml`. Keep your other build
requirements, package discovery settings and project metadata. Remove
any fixed `[project].version` or competing version provider.

```toml
[build-system]
requires = ["setuptools>=84", "wheel", "ionbus-build>=1.0.2.0,<2"]
build-backend = "setuptools.build_meta"

[project]
name = "example-tools"
readme = "README_PIP.md"
dynamic = ["version"]
```

Include `README_PIP.md` in the source distribution so a wheel built
from that archive retains the PyPI description.

The build frontend installs `ionbus-build` in the isolated build
environment. Your users do not need it at runtime unless
your code imports its APIs. If you use a private package index, make sure
the build environment can obtain the helper there.

If you are testing an unreleased checkout, install its wheel and the
other build requirements in a disposable environment. Use
`python -m build --no-isolation` in the consuming project so the build
uses that local installation.

#### Where runtime dependencies go

`[build-system].requires` lists tools used to build the package. Runtime
dependencies are the libraries users need when they install it. Setuptools
reads those dependencies using **one** of the following approaches.

**From a file.** IonBus Utils and Fast Persist keep their runtime
dependencies in `requirements.txt`. To follow that convention, replace
the `[project]` section in the example above with these settings.

```toml
[project]
name = "example-tools"
readme = "README_PIP.md"
dynamic = ["version", "dependencies"]

[tool.setuptools.dynamic]
dependencies = {file = ["requirements.txt"]}
```

Create `requirements.txt` beside `pyproject.toml` with one dependency
per line. For the same example, its entire contents would be

```text
requests>=2.31
```

Commit the file even if your repository normally ignores `*.txt`.
Confirm it appears in `git ls-files requirements.txt` and in the source
archive. Keep test and publishing tools out of the runtime list.

For generated Conda recipes, use these optional overrides in the same file.

```text
duckdb>=1.0  # conda: python-duckdb
some-package>=1  # conda: skip
# conda-only: another-package>=2
```

The CLI maps DuckDB automatically. Other names default to lowercase.
Simple comparisons and comma-separated constraints are supported. Check
exact pins and development tools. Remove direct references before PyPI
publication. For extras, environment markers or other unsupported syntax,
choose an explicit replacement using skip and a Conda-only line, or maintain
a custom recipe. The generated recipe requires the CLI to supply
`IONBUS_BUILD_CONDA_RUN`. Keep the Python range and host tools in the recipe.

**Inline opt-out.** For a short list, keep `dynamic = ["version"]` and add this
line to the existing `[project]` table.

```toml
dependencies = ["requests>=2.31"]
```

IonBus Build itself has no mandatory third-party runtime dependencies.
Its `pyproject.toml` declares optional Python release tools under
`[project.optional-dependencies]`. It needs no `requirements.txt`.

### 2. Supply the version to setuptools

In `setup.py`, pass the result of `get_version()` to `setup()`. Preserve
existing arguments such as `packages` and `package_dir`.

```python
from setuptools import setup
from ionbus_build.files import package_options
from ionbus_build.version import get_version

setup(
    script_name="setup.py",
    version=get_version(),
    **package_options("example_tools"),
)
```

The mapping tells setuptools to package the repository root as
`example_tools`. See [file selection](#choose-installed-files).
`script_name` keeps `setup.py` out of the installed modules.

On a clean checkout tagged `1.2.3`, `get_version()` returns `"1.2.3"`
to setuptools and writes `__version__ = "1.2.3"` to `_version.py` at
the repository root. Check that the source archive includes `_version.py`
and the configured README. Generated projects use the
[file selection settings](#choose-installed-files) in `pyproject.toml`.
IonBus Build uses the same helper for its own distributions. Neither
setup requires a separate `MANIFEST.in`.

Before the first import or build, add these entries to
the root `.gitignore` and commit them with the setup files.

```gitignore
/_version.py
__pycache__/
*.egg-info/
/build/
/dist/
```

Git counts untracked files as local changes. Setuptools can create
`*.egg-info/` between version checks during a single build. Ignoring
generated files keeps the clean tag version stable on repeated builds.

A fresh submodule has no generated version file. In `__init__.py`,
handle that specific case without running Git or importing build tools.

```python
from importlib import import_module

try:
    __version__ = import_module("._version", __name__).__version__
except ModuleNotFoundError as exc:
    if exc.name != f"{__name__}._version":
        raise
    __version__ = "unknown"
```

Projects outside IonBus can keep their existing package layout and pass
a project-relative `version_file` to `get_version()`.

### 3. Build and verify

If your repository has a reachable version tag, build the Python
distributions directly.

```bash
python -m build
```

For a first local build **before any version tag exists**, supply a
one-command override. This example uses a POSIX shell.

```bash
IONBUS_BUILD_VERSION_EXAMPLE_TOOLS=0.1.0.dev0+g0000000 python -m build
```

Look in `dist/` for a wheel and a source archive with the same version.
On a clean tag, run the build twice. After each build, check
`git status --porcelain --untracked-files=all`. Expect identical versions and
no status output. Install the wheel in a fresh environment and check its
metadata.

```bash
python -m pip install dist/example_tools-*.whl
python -c "from importlib.metadata import version; print(version('example-tools'))"
```

Use the exact wheel filename if the directory contains several versions.

## Conda source files

For the `example-tools` project above, save this recipe as
`conda-recipe/meta.yaml`. It assumes a pure Python package that uses
`requests` and supports Python 3.9+. Conda uses `host` to select Python
3.11+ for the build. The `run` minimum matches the project's
`requires-python = ">=3.9"`. The CLI supplies the version during both
rendering and building.

```jinja
{% set version = environ["IONBUS_BUILD_VERSION_EXAMPLE_TOOLS"] %}
package:
  name: example-tools
  version: "{{ version }}"
source:
  path: ..

build:
  number: 0
  noarch: python
  script: python -m pip install . --no-deps --no-build-isolation

requirements:
  host:
    - python >=3.11
    - pip
    - setuptools >=84
    - wheel
    - ionbus-build >=1.0.2.0,<2
  run:
    - python >=3.9
{% for dep in environ["IONBUS_BUILD_CONDA_RUN"].split("|") if dep %}
    - {{ dep }}
{% endfor %}

test:
  imports:
    - example_tools

about:
  summary: "Tools for the example project"
```

To resolve the build helper from the IonBus channel, add the following
to `pyproject.toml`. Set `anaconda_user` to your own upload account
before publishing. Local builds only need the channels.

```toml
[tool.ionbus-build]
conda_channels = ["conda-forge", "ionbus"]
# anaconda_user = "your-account"
```

Production builds render and build the recipe from a temporary copy of
Git-tracked files. Commit the recipe and all local build inputs. The
`build-conda --allow-dirty` mode uses the working directory for local tests.
With IonBus Build 0.1.0.0 or earlier, run Conda releases in a fresh checkout
because ignored files can enter recipes that use `path: ..`.
