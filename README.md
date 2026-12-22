# IonBus Build

IonBus Build lets you build and publish the same Python project to
**PyPI and Conda with one command**. You describe the package once for
setuptools and add a Conda recipe if you want Conda packages. IonBus
Build calculates a version from Git, builds the wheel, source archive
and Conda packages, and checks that their names and versions agree
before uploading them. You can preview the release or build locally
without publishing anything.

For example, tag a clean commit `1.2.3` and both package formats use
`1.2.3`. One commit later, `python -m build` produces a development
version such as `1.2.4.dev1+gabc123`.

- **New project or migration?** [Check or create packaging files](#check-or-create-packaging-files).
- **Prefer manual setup?** Follow the [setup checklist](#minimum-setup-checklist).
- **Where do dependencies go?** See [which files to edit](#which-files-do-i-need).
- **Ready to release?** Go to the [quick start](#quick-start).

## Quick start

This guide covers the 1.0 setup commands and Conda release metapackage.
For a development checkout before publication, run
`python /path/to/ionbus_build check` from a consumer repository.
Generated projects need a 1.x helper in their build environment.

Run `ionbus-build` from the root of the package you want to release.

**1. Set up once.** In a Python 3.11+ environment, install the Conda
release package. It includes `ionbus-build`, Git, and the tools to build,
verify and publish packages to Conda and PyPI.

```bash
conda install -c conda-forge -c ionbus ionbus-build-release
```

With the `conda-forge` and `ionbus` channels configured in Pixi, run
`pixi add ionbus-build-release`. Install any additional build dependencies
specific to your project and set up [publishing credentials](#build-and-publish).

| What you need | Package to install |
| --- | --- |
| Build and publish to both Conda and PyPI (recommended) | `ionbus-build-release` via Conda or Pixi |
| Build wheels and source archives and publish to PyPI | [`ionbus-build[release]` via pip](#alternative-setup) |
| Use the version and tag APIs, including through IonBus Utils | `ionbus-build` via Conda or pip |

All three provide the `ionbus-build` command. Only the Conda release
package installs both sets of publishing tools.

**2. Preview the release.** Start on a clean `main` with the release
changes committed. The CLI calculates the next version from the
previous tag and the latest commit subject, such as `Improve caching #minor`.

```bash
ionbus-build release all --tag --push --dry-run
```

Check the proposed version, files and destinations. The preview leaves
Git and the package registries unchanged.

**3. Publish when ready.** This creates a local tag, builds and verifies
the packages, pushes the branch if needed, publishes to Conda when
configured and then to PyPI, and finally pushes the release tag.

```bash
ionbus-build release all --tag --push
```

If the current commit already has its release tag, omit `--tag` in both
commands. For a local wheel and source archive only, run `python -m build`.
See [other release modes](#preview-a-release) or run `ionbus-build release --help`.

This guide covers integration and release planning.
[README_PIP.md](README_PIP.md) supplies the shorter PyPI project
description. [README_AI.md](README_AI.md) gives agents a migration
and verification checklist.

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
| Build Conda packages | `conda-build` | Use [Conda or Pixi](#quick-start). The [PyPI release](https://pypi.org/project/conda-build/) was withdrawn. |
| Upload to Anaconda.org | `anaconda-client` | Included in the Conda release package and [available separately on PyPI](https://pypi.org/project/anaconda-client/). |

Pip cannot resolve packages from Conda channels. If you already installed
the pip extra in a Conda environment, you can add both tools with
`conda install -c conda-forge conda-build anaconda-client`.

When a project has a Conda recipe, `all` includes Conda. To publish only
to PyPI, use `build-pip` followed by `send-pip`. Without a recipe, `all`
automatically skips Conda.

## Check or create packaging files

Install [IonBus Build](#quick-start) and use Python 3.11+.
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
without an `__init__.py`. Add data or remove unwanted files in the existing
`[tool.ionbus-build]` table in `pyproject.toml`.

```toml
[tool.ionbus-build]
include_extensions = [".md", ".pkl.gz"]
include_files = ["config/defaults.yaml", "resources/*.json"]
exclude_directories = ["tests", "scratch"]
exclude_files = ["internal.py", "docs/notes.md"]
```

Paths start at the package root. A directory name matches at any depth.
Exclusions override inclusions. The root initializer and generated version
are required. The root build script, hidden directories, symlinks, caches,
build outputs, egg metadata, `venv` and `node_modules` are skipped.
`check --files` previews the installed package. Source archives also need
build inputs. A custom setup script can choose different files, so inspect
its wheel. Production builds use a tracked export.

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
6. **Preview and publish** using the [Quick start](#quick-start) when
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

Use Python 3.11 or later for builds and release previews. A project that
only uses the helper at build time can still ship wheels for older Python
versions. The standalone tag API supports Python 3.9 and later.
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
        MANIFEST.in       # optional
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
requires = ["setuptools>=71", "wheel", "ionbus-build>=1.0,<2"]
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
and the configured README. Use `MANIFEST.in` if extra inclusion rules
are needed. Before the first import or build, add these entries to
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

Install the build frontend in your development environment. If your
repository already has a reachable version tag, build directly.

```bash
conda install -c conda-forge python-build pip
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

## Which version do you need?

Suppose the most recent tag is `1.2.3.4` and the next commit has the
subject `Improve caching #minor`. With a clean working tree and no
overrides, these three operations answer different questions.

| Question | How to answer it | Example result |
| --- | --- | --- |
| What would I build from this checkout? | `python -m build` calls `get_version()` | `1.2.3.5.dev1+gabc123` |
| What release would I tag next? | `next_version_from_git()` with the default policy | `1.3.0.0` |
| What is installed in this environment? | `importlib.metadata.version("example-tools")` | `1.2.3.4` if the last release is still installed |

In the development version, `1.2.3.5` advances the last component,
`dev1` means one commit since the tag, and `gabc123` identifies that
commit. The `#minor` marker affects release planning only. Once you tag
the clean commit `1.3.0.0`, a new build uses `1.3.0.0`.

`__version__` reflects the generated file from the last build or editable
install. Moving HEAD alone does not refresh it. An unbuilt checkout
using the agent guide's fallback reports `"unknown"` when the file is absent.

## How the build gets its version

`get_version()` uses the first applicable source in this order.

1. A package-specific override. Uppercase the distribution name, replace
   runs of `-`, `.` or `_` with one underscore and prepend
   `IONBUS_BUILD_VERSION_`. Scope it to the build that needs it.
2. Conda's `PKG_VERSION` when `PKG_NAME` matches the distribution after
   normalization. Use the same version when rendering your Conda recipe.
3. Git when the project root is the checkout root. The default expects
   numeric tags such as `1.2.3`, `1.2.3.4` or `1.2.3rc2`.
4. The source distribution's `PKG-INFO` outside a checkout. A copied
   `_version.py` alone is insufficient.

For tags such as `v1.2.3`, add this optional table to `pyproject.toml`.
The Git tag keeps the prefix and the package version omits it.

```toml
[tool.ionbus-build.version]
tag_prefix = "v"
```

## Local builds and editable installs

When inferring a version from Git, `get_version()` uses the exact release
number only on a clean tagged commit. Tracked changes and untracked files
that Git reports produce a development version ending in `.dirty`.

| Checkout relative to tag `1.2.3.4` | Clean | Dirty |
| --- | --- | --- |
| At the tag | `1.2.3.4` | `1.2.3.5.dev0+gabc123.dirty` |
| One commit later | `1.2.3.5.dev1+gdef456` | `1.2.3.5.dev1+gdef456.dirty` |

The hash identifies the commit. Different local edits can produce the
same version. For release candidates, development builds advance the RC
number, so editing `1.2.3rc2` gives `1.2.3rc3.dev0+gabc123.dirty`.

## Choose the next release version

Development builds count commits from the nearest reachable matching tag.
Release planning separately reads the **subject of the HEAD commit**.
For example, `Fix rounding #bugfix` advances `1.2.3.4` to `1.2.3.5`.

| Subject marker | From `1.2.3` | From `1.2.3.4` |
| --- | --- | --- |
| `#major` | `2.0.0` | `2.0.0.0` |
| `#minor` | `1.3.0` | `1.3.0.0` |
| `#inc` or no marker | `1.2.4` | `1.2.4.0` |
| `#bugfix` or `#patch` | `1.2.4` | `1.2.3.5` |
| `#rc` | `1.2.4rc1` | `1.2.4.0rc1` |

During an RC cycle, an unmarked commit advances `1.2.4rc1` to `1.2.4rc2`.
Use `#prod` to promote it to `1.2.4`. Use an explicit version to switch
release lines. Unknown markers fail by default. Numeric references such
as `#123` are ignored.

You can also calculate versions without invoking setuptools or changing Git.

```python
from ionbus_build.tags import next_version

assert next_version("1.2.3.4", "Improve caching #minor") == "1.3.0.0"
```

## Preview a release

After [setting up the release tools](#quick-start), choose the command
that matches the state of your project.

| Goal | Command from the consuming repository root |
| --- | --- |
| Pick a first version | `ionbus-build release build --tag --version 0.1.0 --dry-run` |
| Calculate a new tag from HEAD | `ionbus-build release build --tag --dry-run` |
| Reuse the tag already on HEAD | `ionbus-build release build --dry-run` |
| Check saved artifacts for an upload | `ionbus-build release send --dry-run` |
| Preview a new tag, build and upload | `ionbus-build release all --tag --dry-run` |

Use `build-pip`, `send-pip`, `build-conda` or `send-conda` to limit the
preview to one package format. Combined modes skip Conda if the recipe
is absent. Conda previews check for `conda-build` or `anaconda-client`
as appropriate.

A dry run reports checks and planned commands without modifying Git,
building or uploading. Local build previews work offline. Publishing
previews check the live remote branch and tags without fetching.
Archive contents, credentials and upload authorization still need
verification. A blocked check returns a nonzero status.

## Build and publish

Follow the [Quick start](#quick-start) to preview and publish a release.
`--tag` creates an annotated local tag. With `--push`, the CLI checks
artifacts and credentials, then pushes the verified commit to the
same-named branch on the configured remote before uploading. It skips
an up-to-date branch, can create a missing branch and refuses a
non-fast-forward update. It verifies the remote before each upload.
Only after all uploads succeed does it push the release tag.

Without `--push`, the release commit normally must already be on the
remote branch. The CLI prints a manual tag command after publication.
Versions through 1.0.0.0 support only the tag portion of `--push`.

If HEAD already has the release tag, omit `--tag`. Use `all --push` to
build and publish or `send --push` to publish existing artifacts.
Single-destination modes `send-pip` and `send-conda` also accept `--push`.
Use `send --push` for both destinations together. Build-only modes
reject `--push`.

If the branch push fails, no package is uploaded. If an upload fails,
the branch stays updated and the tag stays local. If publication succeeds but
the push fails, check the remote and retry only the printed Git command.
Do not repeat the uploads.

The following sequence separates building
from publishing so you can inspect the files before the upload.

```bash
ionbus-build release build --tag
ionbus-build release send --push --dry-run
ionbus-build release send --push
```

- **Build** creates the requested local tag and saves verified files in
  `dist/`. Omit `--tag` to reuse a release tag already on HEAD, including
  after a failed build. A newly created tag stays local until you push it.
- **Send** publishes the saved artifacts for the current tag. Check the
  exact version before running it. **All** builds and publishes in one run.
- **Python** builds use a temporary export of tracked files and
  `python -m build --no-isolation`. Install your project's build
  requirements in the active environment. If the build frontend is
  absent, a setuptools project can fall back to `setup.py`. The wheel
  must contain the generated `_version.py`. Configure `import_name` if
  the module name differs from the normalized distribution name.
- **Conda** builds require `conda-build`. See the
  [working recipe](conda-recipe/meta.yaml) for version lookup. In a consuming
  package, also add `ionbus-build >=1.0,<2` to `host`. Set `IONBUS_BUILD_TMPDIR` to
  an existing directory outside the checkout for a shorter temporary
  path. The tool checks the rendered outputs, disables automatic uploads
  and saves verified files under `dist/conda/<subdir>/`. Recipes using
  `CONDA_SOURCE_SDIST_URL` need verified Python artifacts first.
- **Credentials** are checked before the first upload. Use
  `TWINE_PASSWORD` or a keyring entry for `https://upload.pypi.org/legacy/`
  and `__token__`. Only production PyPI is supported. For Anaconda.org,
  sign in with `anaconda login`. The CLI checks `whoami` and
  reports the login separately from the target account.
- **Recovery** starts by checking the remote services. Conda uploads
  precede PyPI. A failure stops the sequence and reports confirmed and
  outstanding files. Use `send-pip` or `send-conda` for a wholly outstanding
  destination. If one destination partly succeeded, inspect each file
  before retrying. The tool never forces a replacement or deletes a tag.

The default release branch is `main` on `origin`. Set `branch` and `remote`
in `[tool.ionbus-build]` to change them. The `ionbus` profile defaults to
`conda_recipe = "conda-recipe"`, `conda_channels = ["conda-forge", "ionbus"]`
and `anaconda_user = "ionbus"`. List multi-output names in `conda_outputs`.
The default profile uses `conda-forge` and has no upload account.

### Conda source files

For the `example-tools` project above, save this recipe as
`conda-recipe/meta.yaml`. It assumes a pure Python package that uses
`requests` and supports Python 3.11+. The CLI supplies the version during
both rendering and building.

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
    - setuptools >=71
    - wheel
    - ionbus-build >=1.0,<2
  run:
    - python >=3.11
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

## Release safeguards

- With a configured prefix such as `v`, both `--version 1.2.3` and
  `--version v1.2.3` plan the tag `v1.2.3`.
- `--any-branch` checks the current branch against its namesake on the
  configured remote. `--allow-unpushed` waives ancestry verification only
  and cannot be combined with `--push`.
  Publishing previews still require a live remote tag check.
- A matching published Git tag is accepted only when reusing the same
  tag on the same commit. Equivalent spellings block a new release.
- `build-conda --allow-dirty` reserves `dist/conda-local/` for local
  test packages. Upload plans search only `dist/conda/`.
- All other release previews require a clean tree.

Wheel planning currently supports pure-Python `py3-none-any` wheels only.

## Working on IonBus Build itself

This repository bootstraps from its own source. It does not declare
itself as a build dependency. From the checkout root, run
`python -m pytest -q` for tests. Use `./release.sh build --tag --dry-run`
or `release.bat build --tag --dry-run` to preview this checkout. Both
wrappers run `python . release` with the supplied arguments. Bash also
supports the optional `ENV_NAME` override via the local environment runner.
Use the default `ionbus_build` checkout name for Pyright and ty.

For the [Quick start](#quick-start) commands, replace `ionbus-build`
with `python .` to run this checkout instead of an installed release.

See the [agent guide](https://github.com/ionbus/ionbus_build/blob/main/README_AI.md)
for migration and verification steps and the
[design](https://github.com/ionbus/ionbus_build/blob/main/ionbus_build_design.md)
for implementation details and migration status.

## License

MIT. See [LICENSE](https://github.com/ionbus/ionbus_build/blob/main/LICENSE).
