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

For a new project, `init` selects `ionbus_build.backend` and leaves
`setup.py` out of the checkout. It preserves existing setuptools scripts
and backend choices. See [migrating a script](#migrating-an-existing-setuppy).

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
| `--requirements-file` | Create a separate runtime list for legacy workflows. New projects default to inline dependencies. When creating metadata, an existing list is reused unless you pass `--no-requirements-file`. |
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
PyPI displays it as the long description. The generated Conda summary comes
from the project description unless overridden in the Conda table.

### Choose installed files

The backend calls `package_options()` to include Python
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

conda_channels = ["conda-forge", "ionbus"]
# anaconda_user = "your-organization"

[tool.ionbus-build.conda]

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

**Keep one packaging configuration.** With `ionbus_build.backend`, keep
`setup.py`, `setup.cfg` and `MANIFEST.in` out of the project root. The
backend, `check` and `init` reject these files, even when empty. The setup
commands leave conflicting files untouched. Use `[tool.ionbus-build]` for
package files and `[project.scripts]` for console entry points. The backend
rejects `[tool.setuptools]` settings such as `py-modules`, `data-files`
and `script-files` that could install files outside those rules.

Setuptools writes a small `setup.cfg` into source distributions. When
building from an extracted archive with versioned `PKG-INFO` and no
`.git`, the backend accepts only the generated `[egg_info]` defaults
(empty `tag_build` and `tag_date = 0`). Leave this file in the archive.

Existing `setuptools.build_meta` projects can keep their own files.
For those projects, `check` and `init` still flag `MANIFEST.in` for review.
Compare the source archive and wheel before migrating file rules.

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
   [`[project].dependencies`](#where-runtime-dependencies-go) in `pyproject.toml`.
3. **[Configure versioning](#2-supply-the-version-to-setuptools).** Select
   `ionbus_build.backend` and commit the ignore rules and referenced files.
   Handle a missing `_version.py` when importing an unbuilt submodule.
4. **[Build and verify](#3-build-and-verify).** Run `python -m build` from
   a checkout with a reachable version tag. For a project with no tags,
   use the first-build example below. Check the files in `dist/`.
5. **Add Conda if needed.** Enable [recipe generation](#conda-source-files) and
   configure the channels and upload account. With a release tag on HEAD,
   run `ionbus-build release build` to build both formats without uploading.
6. **Preview and publish** using the [Quick start](README.md#quick-start) when
   you're ready to release.

### Which files do I need?

| File | What you supply |
| --- | --- |
| `pyproject.toml` | Package name, build tools, supported Python versions and runtime dependencies or a pointer to a requirements file. |
| `setup.py` | Legacy setuptools integrations and the IonBus Build bootstrap only. |
| `LICENSE` | Keep the project license in Git and reference it in `project.license-files`. |
| `requirements.txt` | Legacy list of runtime dependencies when [configured in setuptools](#where-runtime-dependencies-go). |
| `conda-recipe/meta.yaml` | Optional custom recipe. Omit it for generated recipes. |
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
Build and release commands require Python 3.11 or newer.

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
        LICENSE
        .gitignore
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
requires = ["setuptools>=84", "wheel", "ionbus-build>=1.1.0.0,<2"]
build-backend = "ionbus_build.backend"

[project]
name = "example-tools"
requires-python = ">=3.9"
readme = "README_PIP.md"
license-files = ["LICENSE"]
dynamic = ["version"]
```

Use your actual Python minimum and license filename. Keep the license
text in Git. Set `license` to the applicable SPDX expression if known.
The lower bound on `ionbus-build` ensures both pip and the generated
Conda host environment resolve a version that provides the backend.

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

Keep `pyproject.toml` as the single source of truth. Put build tools in
`[build-system].requires`, runtime libraries in `[project].dependencies`,
and opt-in groups in `[project.optional-dependencies]`. For example, merge
these fields into the existing tables.

```toml
[project]
name = "example-tools"
requires-python = ">=3.9"
dynamic = ["version"]
dependencies = ["duckdb>=1.0", "pandas>=2"]

[project.optional-dependencies]
web = ["flask>=3"]
```

For a Git submodule, you may want just the libraries. From the checkout,
choose one of these commands. The default prints a pip command. Only
`--install` runs pip, using the interpreter running IonBus Build.

```bash
ionbus-build dependencies
ionbus-build dependencies --install
ionbus-build dependencies --extra web --format requirements
ionbus-build dependencies --format conda
```

Repeat `--extra` to combine groups. The requirements format prints one
Python requirement per line, preserving environment markers. Redirect it
to a temporary file if another tool requires one. The Conda format lists
translated runtime dependencies, including base Conda-only additions.
Use `show-recipe` for the complete outputs and build tools. On Python
3.9 and 3.10, install `tomli` to use `dependencies`. Builds require 3.11+.

**Migrating a file-based project.** Move the runtime entries into
`[project].dependencies`, remove only `"dependencies"` from `dynamic` and
remove the corresponding `[tool.setuptools.dynamic]` file reference.
Move any Conda directives into the tables below. Compare the resulting
wheel metadata and Conda recipe before deleting `requirements.txt`.
Existing projects can keep a dynamic file source. Never maintain both.

### 2. Supply the version to setuptools

With `ionbus_build.backend` and a dynamic version, setuptools receives
the version, package directory and selected files automatically. Standard
commands work from the project root.

```bash
python -m build
python -m pip install .
python -m pip install -e .
```

For `example-tools`, the backend maps `example_tools` to the repository
root. It also supports one `src/example_tools/` package. Set
`[tool.ionbus-build].import_name` if the import differs from the
distribution name with hyphens converted to underscores.

#### Migrating an existing setup.py

A project using `setuptools.build_meta` and `setup.py` can keep that
configuration. To migrate, first build a baseline wheel and source
archive. Move any custom metadata, entry points and file rules into
`pyproject.toml`. Keep the legacy build if it needs custom logic that
the backend cannot express.

In a disposable checkout, switch the build requirements and backend
together. Remove the migrated `setup.py`, `setup.cfg` and `MANIFEST.in`
if present, then run `ionbus-build check --files`.
Build again and compare the installed files, versions and dependencies.
The backend rejects a root `setup.py` before setuptools can execute it.
It also rejects competing version providers and package discovery settings.
The helper's own repository retains its bootstrap `setup.py`.

#### Version files and Git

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

For a pure Python package, `init --conda` adds a table to `pyproject.toml`.
An empty `[tool.ionbus-build.conda]` enables generation. The release command
writes a temporary `meta.yaml` outside the checkout. Preview it with
`ionbus-build show-recipe`. The YAML goes to stdout and the name mappings
go to stderr. No build or project import is needed.

### Conda overrides

Keep shared versions in the Python dependencies. Extend the example above
with these settings if your channel calls DuckDB `my-duckdb` and your
package also needs the Git executable in Conda.

```toml
[tool.ionbus-build.conda_names]
duckdb = "my-duckdb"  # Retains >=1.0 from project.dependencies.
# pip-only = false   # Omit this Python requirement from Conda.

[tool.ionbus-build.conda]
conda_only = ["git"]  # Use literal Conda names.
# source = "checkout"  # Or "sdist" for a verified source archive.
# build_number = 0
# check_version = true
# test_imports = ["example_tools"]
# test_commands = ["python -m unittest discover -s tests"]
# test_source_files = ["tests/*.py"]
# test_files = ["run_tests.py"]
# test_platforms = ["linux-64", "osx-arm64"]
# summary = "Short Conda summary"
# description = "Longer Conda description"
# license_family = "MIT"

# Optional additional package for the web extra.
[[tool.ionbus-build.conda.outputs]]
name = "example-tools-web"
extras = ["web"]
# extends = ["example-tools"]  # Defaults to the base package.
# requires_python = ">=3.11"
# include_build_tools = true
# conda_only = ["git"]
```

The pip requirement stays `duckdb>=1.0`. With no override, the built-in
mapping produces `python-duckdb >=1.0`. To replace a constraint as well
as a name, set the Python name to `false` and give the replacement and
constraint in `conda_only`. Check that the substitute actually supplies
the Python API your code imports.

Lookup uses a legacy file's `# conda: name` or `# conda: skip` first,
then project overrides, then built-in mappings, then the lowercased
Python name. Keys ignore case and normalize runs of dots, underscores
and hyphens. Quote keys containing dots in TOML. The same mappings apply
to build requirements and extras. Literal `conda_only` entries and legacy
`# conda-only: name` lines bypass translation.

The host environment includes Python 3.11+, pip and the build requirements.
The runtime Python range comes from `requires-python`. A single noarch
package includes a backport marked `python_version < "3.11"` whenever
the supported minimum is below 3.11, even on newer interpreters. Other
unsupported markers require a Conda override or a custom recipe.

Additional outputs depend on exact builds of their parents. Use `extends`
to combine previously defined outputs. Each adds only the requirements
its parents do not already provide. For `source = "sdist"`, build Python
artifacts first or build both formats together.

### Existing recipes

Keep an external recipe for native builds or custom logic. Configure
`conda_recipe` and `conda_outputs` under `[tool.ionbus-build]` for that mode.
A hand-written recipe with a fixed runtime list still needs manual updates.
Legacy recipes using `IONBUS_BUILD_CONDA_RUN` receive translated dependencies.

To migrate, add the generation settings and run
`ionbus-build show-recipe --compare` while the old recipe is present.
Review the diff, remove the old recipe and external settings, then run
`ionbus-build check`. The release command rejects competing recipe sources.
Set download channels with `conda_channels` and the upload account separately
with `anaconda_user` under `[tool.ionbus-build]`.
