# IonBus Build agent guide

Use this guide to integrate `ionbus-build` into a Python project or maintain
the helper itself. The [README](README.md) contains a complete setuptools
example. The [design](ionbus_build_design.md) also describes future
features. Check current behavior against the code before acting.

## Choose the task

| Request | Use | Effect |
| --- | --- | --- |
| Version a real build | `ionbus_build.version.get_version` in `setup.py` | Returns a string and writes a Python file |
| Build a wheel and source distribution | `python -m build` in the project root | Writes artifacts to `dist/` |
| Calculate from a known tag and subject | `ionbus_build.tags.next_version(tag, subject)` | Pure calculation |
| Calculate from Git | `ionbus_build.tags.next_version_from_git(repo_dir)` | Reads Git without writing files |
| Check a release plan | `ionbus-build release MODE --dry-run` | Reports checks and proposed commands |

Use Python 3.11+ for builds, editable installs and release previews. Keep
the base package and tag API importable on Python 3.9+. Do not raise a
consumer's runtime minimum solely for this build dependency.

## Integrate a consuming project

### 1. Inspect the repository first

Run `git status --short --branch`, `git rev-parse --show-toplevel` and `git
tag --list`. Check the active interpreter with `python --version`. Read
`pyproject.toml`, `setup.py`, `MANIFEST.in`, `.gitignore`, package
initialization, release scripts, CI and any Conda recipe. Identify the
distribution name, import path, package layout, existing tag prefix and
supported Python versions. Preserve unrelated settings and local edits.

### 2. Check the backend

The integration below assumes setuptools. If the project uses another
backend, establish its version hook before editing. Avoid switching backends
as a side effect.

### 3. Declare the helper

Add `ionbus-build` to `[build-system].requires`. Keep existing setuptools
and wheel requirements. In `[project]`, keep `name`, remove a static
`version` and add `"version"` to `dynamic` once. Remove competing version
providers after checking their other uses. Only add a runtime dependency if
the shipped code imports the helper.

For IonBus packages, use `README.md` for the repository guide and
`README_PIP.md` for the shorter PyPI description. Set
`readme = "README_PIP.md"` under `[project]`. Include the file in the
sdist and use absolute URLs for links on PyPI. Preserve another project's
existing README convention unless a change is requested.

### 4. Wire the existing setup call

Import `get_version` from `ionbus_build.version`. Pass
`version=get_version(version_file=...)` to the existing `setup()`. Keep
package discovery, data and entry points. Run from the project root or pass
`project_root` explicitly. Use a relative path within that root. The package
directory must exist.

### 5. Keep generated files out of Git and in distributions

Select the row matching the package. Add the exact ignore rule and check it
with `git check-ignore -v PATH`. If the file is already tracked, report it
before removing it from the index. Check both archives after building.

| Layout | `version_file` | Root `.gitignore` rule |
| --- | --- | --- |
| Root is the package | `"_version.py"` (default) | `/_version.py` |
| Package subdirectory | `"example_tools/_version.py"` | `/example_tools/_version.py` |
| Source tree | `"src/example_tools/_version.py"` | `/src/example_tools/_version.py` |

### 6. Keep source imports usable

If the package exposes `__version__` and must also work as an unbuilt
checkout or Git submodule, use this pattern in the package's `__init__.py`.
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

Make the same helper available in the recipe's host environment for
non-isolated builds. Preserve runtime pins. Feed the selected version to
recipe rendering and the Python build. For `example-tools`, a recipe can
read the required value with `{% set version =
environ["IONBUS_BUILD_VERSION_EXAMPLE_TOOLS"] %}`. The Python build also
accepts Conda's `PKG_VERSION` when `PKG_NAME` matches. Keep existing release
automation until the replacement can execute every required step.

## Verify a migration

Use a disposable checkout or a temporary copy for tests that create Git
history or artifacts. Never create test tags in the user's repository.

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

4. Confirm the build did not introduce new tracked changes. In a
   disposable checkout verify a clean tag, an edit at the tag, and a
   commit after it. For `1.2.3` expect `1.2.3`, `1.2.4.dev0+gHASH.dirty`
   and `1.2.4.dev1+gHASH` respectively. Try `python -m pip install -e .`
   with local edits. A release preview should still reject a dirty tree.
5. Report the commands run, versions observed, new files, skipped checks
   and any remaining blockers. Distinguish a preview from a real build.

## Preview releases and diagnose failures

Install `ionbus-build[release]` in an active Python 3.11+ environment. Run
from the consuming Git root. Start with the applicable offline check.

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

The CLI requires `--dry-run`. If asked to execute a release, identify the
project's actual release procedure. A request to preview or integrate does
not authorize committing, tagging, pushing or publishing.

## Maintain IonBus Build itself

This repository is a special case. Its `setup.py` loads the local helper
directly to avoid a circular build dependency. Keep that bootstrap here. For
ordinary consumers use the public import shown above.

- `tags.py` owns tag discovery, standard rules and legacy compatibility.
  Preserve the Python 3.9 import boundary and avoid release dependencies.
- `version.py` resolves build metadata. `release/config.py` reads TOML.
  `release/git.py` validates tags and remotes. `release/cli.py` plans
  artifacts and reports checks.
- Use `python . release build --tag --dry-run` in this checkout to test
  local CLI changes. The installed command may point at another version.
- Use the standard `ionbus_build` checkout name for Pyright and ty.
  Run the following from the repository root. Check for skipped legacy
  comparisons if `ionbus_utils` is unavailable.

```bash
python -m pytest -q -rs
ruff check --extend-select I .
black --check .
pyright .
ty check .
git diff --check
```

Keep [README_PIP.md](README_PIP.md) concise and accurate for PyPI.
Update the README and this guide when public behavior changes. Keep
future proposals in the design document separate from working commands.
