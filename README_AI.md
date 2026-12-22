# IonBus Build agent guide

IonBus Build coordinates PyPI and Conda builds and releases from one
Git version. Setuptools and generated Conda recipes use the same runtime
dependencies. Check hand-written recipes separately. Before publication, run
`python /path/to/ionbus_build check` from the consumer checkout.

## Inspect or initialize a consumer

Run `ionbus-build check` first. Use `check --diff` to preview suggested
changes. For a new root package or single `src/` package, preview
`ionbus-build init --requires-python ">=3.9" --conda --dry-run` with
the project's actual supported minimum and omit `--conda` if unnecessary.
Prefer `[project].dependencies` as the single source of truth. Avoid
creating `requirements.txt`. Preserve existing dynamic projects during
setup. Use `ionbus-build dependencies` to preview the pip command.
If the minimum is unknown, ask.
See [setup options](README_SETUP.md#check-or-create-packaging-files).

Run `check --files` to review recursive Python discovery, including
directories without initializers. Case-insensitive `README*.md` files
under the package root ship automatically, including `README_AI.md`.
Set `include_readmes = false` in `[tool.ionbus-build]` to opt out.
Check `include_extensions`, `include_files`,
`exclude_directories` and `exclude_files` in `[tool.ionbus-build]`. Confirm
the flat repository name matches the import. Verify tracked inputs even
when ignored locally. Keep generated `_version.py` ignored in the repository.
An empty Git repository gets a root initializer with a version fallback.

Remove `--dry-run` only for an authorized setup request. No existing file
will be rewritten. Review CHECK, EDIT and OPTIONAL comments, the dependency
mapping and the upload account. Rerun `check`. Status 1 means work remains,
including files proposed by previews. Status 2 means an error. A successful
check cannot validate arbitrary Python or Jinja logic. Verify the build.
Keep Git writes confined to disposable test repositories. Never stage,
commit or tag in a working checkout. Never push, even to a local test
remote. Leave publication and tag pushes to the maintainer.

Use this guide to integrate `ionbus-build` into a Python project or maintain
the helper itself. Start with the [minimum setup checklist](README_SETUP.md#minimum-setup-checklist)
and the setuptools example. The [design](ionbus_build_design.md) records migration status
and implementation details. Check current behavior against the code before acting.

## Quick start for an existing package

For maintainers, prefer `conda install -c conda-forge -c ionbus ionbus-build-release`
or `pixi add ionbus-build-release` with those channels configured.
This installs both release toolchains. Keep `ionbus-build` as the lightweight
dependency for consumer builds and the Utils runtime. Use unpinned names
in install commands and keep compatibility bounds in project metadata.
For a pip-managed PyPI release, use `python -m pip install "ionbus-build[release]"`.
Check Git and the project's build requirements separately. The extra
includes archive verification, but omits `conda-build` and `anaconda-client`.
Only the latter is available as a current PyPI package. For Conda work,
check for `conda-build` before building and `anaconda` before uploading.
See [alternative setup](README_SETUP.md#alternative-setup) for installation details.

If a recipe exists, `all` includes Conda. For a requested PyPI-only
release, use `build-pip` and `send-pip`. If Conda tools are missing for
a combined release, report the missing prerequisites and preserve the
requested destinations.

Use the installed `ionbus-build` command from the consuming repository
root in a Python 3.11+ release environment. Check `ionbus-build release --help`,
the working tree, branch, current tag and latest commit subject. For a
clean, committed release with a previous reachable tag, preview with

```bash
ionbus-build release all --tag --push --dry-run
```

Report the calculated version, destinations and any blocked checks.
Stop after the preview. The maintainer runs the following command.

```bash
ionbus-build release all --tag --push
```

Omit `--tag` in both commands if HEAD already carries the release tag.
Let the CLI calculate new versions. If an existing project appears to
have no prior release, check `git tag --merged HEAD` and the checkout
history before considering an override. See the
[release guide](README_RELEASE.md#build-and-publish) for setup and recovery.

## IonBus layout rule

Every IonBus repository must work as an unbuilt Git submodule and as an
installed package. The repository root **is** the import package. Keep
`__init__.py`, modules, `LICENSE` and `pyproject.toml` at that root.
Do not introduce `src/` or a second directory named after the package.
Keep subpackages under the root. Preserve the existing layout in
non-IonBus projects.

## Choose the task

| Request | Use | Effect |
| --- | --- | --- |
| Version a real build | `ionbus_build.backend` with a dynamic version | Returns a string and writes a Python file |
| Build a wheel and source distribution | `python -m build` in the project root | Writes artifacts to `dist/` |
| Calculate from a known tag and subject | `ionbus_build.tags.next_version(tag, subject)` | Pure calculation |
| Calculate from Git | `ionbus_build.tags.next_version_from_git(repo_dir)` | Reads Git without writing files |
| Check a release plan | `ionbus-build release MODE --dry-run` | Reports checks and proposed commands |

Use Python 3.11+ for builds, editable installs and release previews. Keep
the base package and tag API importable on Python 3.9+. Do not raise a
consumer's runtime minimum solely for this build dependency. Older interpreters can import
the runtime package and use the tag APIs.
For pip users on those versions, publish a compatible wheel. Installing
from an sdist requires Python 3.11+. Keep Conda's `host` Python at 3.11+
and match `run` to the project's `requires-python` constraint.

## Integrate a consuming project

### 1. Inspect the repository first

Run `git status --short --branch`, `git rev-parse --show-toplevel` and `git
tag --list`. Check the active interpreter with `python --version`. Read
`pyproject.toml`, `setup.py`, `MANIFEST.in`, `.gitignore`, package
initialization, release scripts, CI and any Conda recipe. Identify the
distribution name, import path, package layout, existing tag prefix and
supported Python versions. Preserve unrelated settings and local edits.

### 2. Check the backend

Use `build-backend = "ionbus_build.backend"` for new consumers. The
backend delegates to setuptools and activates file selection only during
its own hooks. Preserve existing backends unless migration was requested.
Keep `setup.py`, `setup.cfg` and `MANIFEST.in` out of the root when using
this backend. Move file rules to `[tool.ionbus-build]` and entry points
to `[project.scripts]`. The backend rejects setuptools `data-files` and
`script-files`. Preserve the generated `[egg_info]` defaults in extracted
source distributions. Verify a wheel built from the archive.

### 3. Declare the helper

For IonBus consumers, include `setuptools>=84`, `wheel` and
`ionbus-build>=1.1.0.0,<2` in `[build-system].requires`. In `[project]`,
keep `name`, remove a static `version` and add `"version"` to `dynamic` once. Remove competing version
providers after checking their other uses. Only add a runtime dependency if
the shipped code imports the helper.

Preserve the project's runtime dependency format. Use either inline
`[project].dependencies` or a dynamic `dependencies` entry with
`[tool.setuptools.dynamic]` pointing to a tracked `requirements.txt`.
For file-based projects, check that the sdist contains the file and
that wheel `Requires-Dist` entries match the intended dependencies.
See [both examples](README_SETUP.md#where-runtime-dependencies-go).

For IonBus packages, use `README.md` for the repository guide and
`README_PIP.md` for the shorter PyPI description. Set
`readme = "README_PIP.md"` under `[project]`. Include the file in the
sdist and use absolute URLs for links on PyPI. Preserve another project's
existing README convention unless a change is requested.

### 4. Verify package discovery

Run `ionbus-build check --files`. The backend calls `get_version()` before
`package_options()`, so the generated version is included even on a fresh
clone. Confirm `import_name`, data files, exclusions and the tracked license.
For migration, [compare archives](README_SETUP.md#migrating-an-existing-setuppy)
with the legacy build. Keep custom logic on `setuptools.build_meta` until
it has a tested equivalent. Preserve the helper's bootstrap script.

### 5. Keep generated files out of Git and in distributions

Commit these entries in the root `.gitignore` before importing or building.

```gitignore
/_version.py
__pycache__/
*.egg-info/
/build/
/dist/
```

Untracked build output can change the version during a build. Verify with
`git check-ignore -v _version.py` and include `_version.py` in the sdist
and wheel. For external projects with another layout, pass the actual
project-relative `version_file` and ignore that path instead.

### 6. Keep source imports usable

For IonBus packages exposing `__version__`, use this pattern in the
repository's root `__init__.py`.
It only handles the missing generated module. Do not run Git or write files
on package import.

```python
from importlib import import_module

try:
    __version__ = import_module("._version", __name__).__version__
except ModuleNotFoundError as exc:
    if exc.name != f"{__name__}._version":
        raise
    __version__ = "unknown"
```

Use `importlib.metadata.version("example-tools")` to inspect the installed
distribution. Read `example_tools.__version__` to check the imported code.
If they differ, inspect `example_tools.__file__` for a checkout shadowing
the installed wheel and check whether the generated file is stale.
Rebuild or reinstall after changing commits. Do not call `get_version()`
to inspect the installed version. It writes to the source tree.

### 7. Match existing tags

For `v1.2.3` set `tag_prefix = "v"` under `[tool.ionbus-build.version]`.
Omit it for `1.2.3`. Standard automatic increments support three or four
components. The CLI reads TOML. Standalone tag functions take a policy
explicitly. For example,

```python
from ionbus_build.tags import VersionPolicy, next_version

policy = VersionPolicy(tag_prefix="v")
assert next_version("v1.2.3", "Fix rounding #bugfix", policy=policy) == "1.2.4"
```

### 8. Check Conda if present

For pure Python packages, enable `[tool.ionbus-build.conda]`. Use
`[tool.ionbus-build.conda_names]` for local renames or skips and
`conda_only` for additions. Preview `ionbus-build show-recipe` and compare
with the wheel requirements. See the [override examples](README_SETUP.md#conda-overrides).
Use `show-recipe --compare` during migration. Preserve custom recipes
until their outputs have been verified. Never enable both modes for a
release. Keep conda-forge first and configure uploads separately.

## Verify a migration

Use a disposable checkout or a temporary copy for tests that create Git
history or artifacts. Never create test tags in the user's repository.

Before building, test an unbuilt submodule with its runtime dependencies
available. Run from its parent directory in a fresh interpreter. Verify
the import path so an installed wheel cannot mask a broken submodule.

```python
from pathlib import Path
import example_tools

assert Path(example_tools.__file__).resolve() == Path(
    "example_tools/__init__.py"
).resolve()
assert example_tools.__version__ == "unknown"
assert not Path("example_tools/_version.py").exists()
```

1. Run the project tests. Build with `python -m build`. If the helper
   is only available locally, first install its wheel and the consumer's
   other build requirements into a disposable environment. Then use
   `python -m build --no-isolation`. Report which path was tested.
2. Run `python -m twine check dist/*` in a fresh output directory.
   Inspect the wheel with `python -m zipfile -l PATH_TO_WHEEL` and the
   source archive with `python -m tarfile -l PATH_TO_SDIST`. Confirm the
   generated file appears in both and the sdist contains `PKG-INFO`.
   For IonBus packages, verify that the sdist contains `README_PIP.md`
   and that the wheel's `METADATA` description matches that file.
3. Install the exact wheel in a fresh environment. Change to a directory
   outside the checkout. Adapt the following check to the actual names
   and expected version. Test the minimum runtime separately if available.

```python
from importlib.metadata import version
import example_tools

assert version("example-tools") == example_tools.__version__ == "1.2.3"
```

4. In a disposable checkout, run `git status --porcelain --untracked-files=all`
   after the import check and after each of two builds at a clean tag.
   Expect no tracked changes or untracked files and the same release version
   both times. Also verify an edit at the tag and a
   commit after it. For `1.2.3` expect `1.2.3`, `1.2.4.dev0+gHASH.dirty`
   and `1.2.4.dev1+gHASH` respectively. Try `python -m pip install -e .`
   with local edits. A release preview should still reject a dirty tree.
5. Report the commands run, versions observed, new files, skipped checks
   and any remaining blockers. Distinguish a preview from a real build.

## Preview releases and diagnose failures

Check the active Python 3.11+ release environment against the
[setup instructions](README.md#quick-start). From the consuming Git
root, start with the applicable offline check.

- First release with no matching tag and a chosen starting version
  `ionbus-build release build --tag --version 0.1.0 --dry-run`
- Untagged HEAD after a release
  `ionbus-build release build --tag --dry-run`
- Existing tag on HEAD
  `ionbus-build release build --dry-run`

If blocked, read every `BLOCKED` line. Check the branch, local changes,
reachable tags, configured prefix, HEAD subject and active interpreter. An
override can mask Git behavior. Check for the package-specific
`IONBUS_BUILD_VERSION_<DIST>` and matching Conda variables before testing.
Never print credentials or dump the full environment.

- **No version found.** Check for shallow history, missing tags or a
  source copy without `PKG-INFO`. For a first local build use a scoped
  override as shown in the README. Never invent a release tag.
- **Unexpected increment.** Inspect `git log -1 --format=%s`, including
  the merge subject. Build-time development versions ignore markers.
  A conflicting or misspelled marker should be resolved explicitly.
- **Publishing checks.** `send` and `all` query the live remote. A
  successful preview does not prove upload permissions. Use local bare
  remotes for automated tests. Keep dirty Conda builds in `dist/conda-local/`.
  Do not bypass failed safeguards automatically.

Keep `--dry-run` for previews. Without it, `build --tag` creates a local
tag, `send` uploads saved packages and `all` builds and publishes. A
request to preview or integrate does not authorize committing, tagging,
pushing or publishing. For an authorized release, verify the intended
commit and version first. Reuse an existing tag without `--tag`.
Check the reported Anaconda.org login and target account. Confirmed
uploads go to Conda first and then PyPI. If execution stops, check the
services before retrying any file. Tags stay local by default.
The maintainer can add `--push` to `all` or
the `send`, `send-pip` or `send-conda` step. This updates the branch before
publication and pushes only the release tag after all uploads succeed.
A failed upload can leave the branch updated. Preview with the same
flags and `--dry-run`. If the push fails after publication, check the
remote and give the maintainer the printed Git command for recovery.

## Maintain IonBus Build itself

This repository is a special case. Its `setup.py` loads the local helper
directly to avoid a circular build dependency. Keep that bootstrap here.
Use the shared `package_options` rules in `pyproject.toml`. Python tests
ship by default. Check both the wheel and sdist when excluding directories.
For ordinary consumers use the public import shown above.

When migrating a consumer, link its maintainer docs to the
[shared release guide](https://github.com/ionbus/ionbus_build/blob/main/README_RELEASE.md#build-and-publish).
Keep only project-specific instructions there. For IonBus Build itself,
replace `ionbus-build` with `python .` in the quick start to exercise
the checkout's CLI.

- `tags.py` owns tag discovery, standard rules and legacy compatibility.
  Preserve the Python 3.9 import boundary and avoid release dependencies.
- `version.py` resolves build metadata. `release/config.py` reads TOML.
  `release/git.py` validates tags and remotes. `release/cli.py` handles
  preflight and `release/execute.py` runs the selected steps.
  `release/builds.py` stages outputs, `release/artifacts.py` checks
  archive contents and `release/publish.py` handles upload clients.
- Use `python . release build --tag --dry-run` in this checkout to test
  local CLI changes. The installed command may point at another version.
- Use the standard `ionbus_build` checkout name for Pyright and ty.
  Run the following from the repository root. Check for skipped legacy
  comparisons if `ionbus_utils` is unavailable.

```bash
python -m pytest -q -rs -k 'not test_push_only_release and not test_push_after_send'
ruff check --extend-select I .
black --check .
pyright .
ty check .
git diff --check
```

The two excluded test groups exercise pushes to local bare repositories.
For the minimum setuptools check, run the consumer builds against both the
installed backend and an isolated setuptools 84.0.0 target. The helper
itself continues to build with the environment's newer setuptools.

```bash
minimum=$(mktemp -d)
python -m pip install --target "$minimum" --no-deps setuptools==84.0.0
IONBUS_TEST_SETUPTOOLS84="$minimum" python -m pytest -q tests/test_project.py
```

Keep [README_PIP.md](README_PIP.md) concise and accurate for PyPI.
Update the README and this guide when public behavior changes. Keep
future proposals in the design document separate from working commands.
