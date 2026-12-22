# IonBus Build design for versioning and releases

This document describes the shared implementation and the remaining
consumer migrations. See the [release guide](README_RELEASE.md#build-and-publish)
for commands. The [prior review](archive/iurp_feedback.md) is historical.

IonBus Build provides version calculation, tagging rules and a release
command for Windows and Unix. External projects can use it independently.
Consumers keep their package metadata, recipes and integration tests,
and call the installed CLI directly.

| Distribution | Runtime | Status |
| --- | --- | --- |
| `ionbus-build` | 3.9+ | Published on PyPI and Conda. Version 0.1.0.0 added `--push`. |
| `ionbus-utils` | 3.9+ | Migrated. Existing Git callers retain the legacy API. |
| `ionbus-fast-persist` | 3.9+ | Migrated. Runtime dependencies come from `pyproject.toml`. |
| `ionbus-fintech` | 3.11+ | Pending migration of release checks. |
| `ionbus-parquet-cache` | 3.9+ | Pending removal of the fixed environment. |
| `ionbus-flapi` | 3.9+ | Pending verification of six Conda outputs. |

All six projects use Python 3.11+ for packaging and release operations.

## Project setup commands

`ionbus-build check` and `ionbus-build init` use one read-only planner.
See the [setup guide](README_SETUP.md#check-or-create-packaging-files) for
options. Neither executes user code or modifies Git. `check` only reports
findings. `init` creates missing files after validating the complete plan.
Both use `--diff` for read-only unified diffs of planned files and simple
suggestions for TOML and ignore rules. Custom logic needs manual review.

```bash
ionbus-build check
ionbus-build init --requires-python ">=3.9" --conda --dry-run
ionbus-build init --requires-python ">=3.9" --conda
ionbus-build check
```

Status 0 means complete, 1 indicates outstanding setup work, and 2 signals
invalid input or an error. Setup checks run independently of releases.

### Identify the project

1. Inspect `pyproject.toml` as TOML and check the directory layout without
   importing the package or executing `setup.py`. This command must work
   before a release configuration exists.
2. Start with the IonBus layout, where the repository root contains
   `__init__.py`. For `example_tools/` default to the import name
   `example_tools` and distribution name `example-tools`. Respect an
   existing `[project].name` and `[tool.ionbus-build].import_name`.
   Allow `--name` and `--import-name` to resolve missing or ambiguous names.
   Report conflicts with existing metadata before writing anything.
3. Preserve existing Python support. If the minimum is unknown, show
   how to supply `--requires-python`. Do not infer it from the developer's
   interpreter. Avoid guessing a license, authors, credentials or account.
4. Support one package in `src/` by setting its package root, discovery
   and version path together. For other backends and ambiguous layouts,
   stop and recommend manual integration.

### File handling

Use `ionbus_build.backend` by default for new consumers. Preserve existing
setuptools scripts and generate the missing legacy script only for
projects configured for that path.

| File | If missing | If present |
| --- | --- | --- |
| `pyproject.toml` | Generate setuptools build requirements, project name, dynamic version and chosen dependency source. | Keep all contents. Report a fixed version, conflicting provider or missing settings and show suggested TOML edits. |
| `setup.py` | Skip for the IonBus backend. Generate only for legacy setuptools projects. | Preserve custom logic. Show the expected integration snippet for review without executing it. |
| `requirements.txt` | Only create a separate file on explicit `--requirements-file` request. | Reuse a compatible runtime list for new TOML. Preserve any dependency source already configured in existing TOML. |
| `.gitignore` | Create the [generated-file rules](README_SETUP.md#2-supply-the-version-to-setuptools). | List missing patterns for the user to add. |
| `conda-recipe/meta.yaml` | With `--conda`, enable temporary recipe generation in TOML. | Preserve the recipe, including custom paths and multiple outputs. Report missing integration settings. |

Require a Git root. For a flat package the folder must match the import.
Create a missing initializer in an empty repository. Generate a missing
ignored version placeholder during init. Check ignore behavior with Git,
and flag untracked build inputs even when personal rules hide them.
Use README_PIP.md, then README.md when available for Python metadata.
Set Conda summary, homepage and license independently under about.

Use the same [file selection](README_SETUP.md#choose-installed-files) for
`check --files` and the backend. Include nested Python even
without initializers. Include case-insensitive `README*.md` files under
the package root unless `include_readmes = false`. This switch controls
automatic selection only. Explicit inclusions still apply and exclusions
win. Keep `[project].readme` independent of installed file selection.
Only include other package data by explicit rule.
IonBus Build uses these rules itself. Include Python tests by default.
Apply explicit exclusions to setuptools source discovery as well as the
wheel so its automatic test discovery cannot restore excluded files.

Leave existing application code, README files, `MANIFEST.in` and other project
files alone. Report missing referenced files. Use the inline consumer templates in
`release/templates.py`. IonBus Build's own `setup.py`
bootstraps itself and would be incorrect in a consumer.

**Never overwrite an existing path.** Treat symlinks and non-file
collisions as conflicts. Reject writes outside the project, including via
a symlinked recipe directory. Validate the complete plan before writing.
Use exclusive creation and stop if a path appears after planning.
Report any files already created. A rerun should leave them unchanged.

### Make generated files easy to edit

Each new file starts with a short comment explaining its purpose, what
to change first, and how to find the remaining edits. Put instructions
immediately above the relevant field. Use the same searchable words in
every file and in the command's summary.

| Marker | What to do |
| --- | --- |
| `EDIT` | Supply a missing value. State which operation needs it and show a valid example. |
| `CHECK` | Confirm a detected value or proposed default. Explain where it came from and what else must agree with it. |
| `OPTIONAL` | Enable a feature only if needed. Keep example settings commented out. |

Generate only the guidance relevant to this project. Explain which values
the tool manages automatically, such as the version. Keep markers in
comments, never in active settings. Omit the setting if it is optional.
If a required value cannot be determined safely, request it before
creating the file. Existing files receive suggestions in the report only.

Example excerpt from a generated `pyproject.toml` for `init --conda`:

```toml
# This file tells setuptools what to build and IonBus Build where to publish.
# First check the package name and Python minimum. Search for EDIT before
# publishing, CHECK for inferred values and OPTIONAL for extra features.

[project]
# CHECK Derived from example_tools/. This is the name users install.
name = "example-tools"
# CHECK Match the oldest supported runtime in the Conda recipe.
requires-python = ">=3.11"
# Git supplies the version. Declare runtime dependencies here.
dynamic = ["version"]
dependencies = ["requests>=2.31"]

[tool.ionbus-build]
# CHECK Search these channels for build dependencies. The ionbus channel
# supplies ionbus-build. Channel order does not choose an upload account.
conda_channels = ["conda-forge", "ionbus"]
# EDIT Before publishing to Anaconda.org, uncomment and replace the example
# with your user or organization. Leave this commented for local builds.
# anaconda_user = "your-organization"

[tool.ionbus-build.conda]
```

For new Conda configurations, use the channel order shown above. Leave
the upload account unset. When TOML already exists, show the suggested
settings and respect the project's channel policy.

| Other generated file | Header and nearby annotations |
| --- | --- |
| Legacy `setup.py` | Explain the import name and source directory. Mark both `CHECK` and show the expected import. Explain why `get_version()` should stay in place. |
| `requirements.txt` | Explain one runtime dependency per line. Give a commented example such as `# requests>=2.31`. Show Conda mapping directives. |
| `.gitignore` | Explain why generated files affect versioning. Mark the version-file path for review and anchor `/build/` and `/dist/` at the repository root. |

Print a checklist with file names and line numbers for outstanding
edits. Distinguish requirements for local builds from those for uploads.
Validate actual settings even if someone deletes the comments. Test that
examples are commented out, annotated files parse, and no generated
configuration selects an upload account without explicit input.

### Dependency review and results

For new metadata, show how a detected `requirements.txt` would be used.
Flag pip-only directives, editable installs and ambiguous development
lists for review. Never combine file-based and inline runtime dependencies.
Default to inline project dependencies as the single source of truth.
Check direct references, exact pins and likely development tools.
Temporary recipes derive dependencies directly from project metadata.
Keep `IONBUS_BUILD_CONDA_RUN` for compatibility with external recipes. See the [mapping rules](README_SETUP.md#where-runtime-dependencies-go).
Validate the same conversions before tagging. Preserve existing recipes,
including manual dependency mappings. Download channels and upload
accounts are independent.

Example preview for an existing flat package with a requirements file:

```text
CREATE  pyproject.toml             use requirements.txt
NOTE    ionbus_build.backend       map example_tools to .
KEEP    requirements.txt           existing runtime list
REVIEW  .gitignore                 missing *.egg-info/ and dist/
REVIEW  pyproject.toml             preview with ionbus-build show-recipe
```

End with the files created or skipped, required manual edits and a link
to [build verification](README_SETUP.md#3-build-and-verify). Distinguish
incomplete setup from success with a nonzero exit status.

Static inspection covers common setuptools calls and literal recipe lists.
It does not resolve computed requirements, renamed Conda packages or Jinja
expressions. Native source indicators block automatic noarch generation.

### Acceptance tests

Cover a new flat package, each missing-file combination, an existing
custom configuration, unsafe paths, invalid TOML, conflicting names,
inline and file-based dependencies, and a second run with no changes.
Compare preview and execution plans and verify existing files byte for
byte. Test from an installed wheel outside this repository. Build the
generated example, verify the wheel metadata and check the unbuilt
submodule import. Test Conda separately with a reviewed recipe.

## 1. Package layout and Python support

```text
ionbus_build/
    __init__.py
    version.py      # get_version and generated version files
    tags.py         # public tag APIs, policies and errors
    release/
        __init__.py
        cli.py         # argument handling and preflight
        config.py
        git.py
        artifacts.py
        builds.py
        execute.py
        publish.py
```

Every IonBus package uses its repository root as the import package so
it can be used directly as a Git submodule as well as installed from a
distribution. Keep the root `__init__.py` and map the package name to
`"."` in setuptools. Do not add a `src/` layer to IonBus packages.

### Runtime compatibility and build requirements

Preserve Python 3.9 as the runtime minimum for `ionbus-utils`,
`ionbus-parquet-cache`, `ionbus-fast-persist` and `ionbus-flapi`.
This covers prebuilt wheels, Conda packages and direct imports from Git
submodules with their runtime dependencies installed. Keep
`ionbus-fintech` at Python 3.11+. Other projects choose their own minimum.

IonBus Utils imports `ionbus_build.tags`, so the base IonBus Build
package also needs `requires-python = ">=3.9"` and a Python 3.9-compatible
Conda runtime. Keep its initializer and Git APIs importable without
loading build tools. A submodule checkout must import without a generated
`_version.py`. Use `"unknown"` if a package exposes `__version__` and
the file is absent. Never calculate a version at import time.

Require **Python 3.11 or later for packaging and every IonBus Build CLI
command**. This covers `get_version()`, builds from source distributions,
local builds, dry runs and official releases. Check the interpreter before
importing `tomllib` or release-only modules. Keep the CLI launcher
importable on older runtimes so it can explain the minimum version.

Use Python 3.11+ in Conda `host` requirements and retain each package's
runtime minimum in `run`. Utils, Parquet Cache and Fast Persist use
a `# [py<311]` selector for `backports.strenum`. Ensure a `noarch` build
on 3.11+ still supplies the backport on older runtimes. Check the
resulting package dependencies and test the same artifact on both
runtime versions.

The Conda recipe publishes two outputs. `ionbus-build` contains the
Python library and CLI entry point with only Python as a runtime dependency.
`ionbus-build-release` is a Python 3.11+ metapackage pinned to the exact
base build. It adds Git, Python packaging and upload tools, Conda Build
and Anaconda Client. Verify both outputs and publish the base first.

The pip `release` extra supplies `build`, `twine`, `packaging`, `keyring`
and `conda-package-streaming`. It supports Python builds and PyPI uploads.
The streaming library reads package metadata for verification. Conda
builds invoke `conda-build` and Anaconda.org uploads invoke `anaconda`
from `anaconda-client`. Both executables must be on the release environment's
search path for a combined release. The extra installs neither.

Pip cannot install from Conda channels. The [conda-build PyPI release](https://pypi.org/project/conda-build/)
was withdrawn. [Anaconda Client](https://pypi.org/project/anaconda-client/)
is available separately on PyPI. Recommend `ionbus-build-release` through
Conda or Pixi for a single installation that covers both destinations.

## 2. Build-time versioning

### Public build APIs

Keep these imports stable for 1.x consumers. Both calls require Python
3.11 or later and run from the project root.

- `ionbus_build.version.get_version()` resolves the version and writes
  the generated version module.
- `ionbus_build.files.package_options(module, directory=".")` returns
  setuptools keyword arguments for [file selection](README_SETUP.md#choose-installed-files).
  Call it after version generation so the generated module is included.
  Pass the package directory relative to the project root for a src layout.
  Keep the original `ionbus_build.release.files` import working.

### Consumer backend

```toml
[build-system]
requires = ["setuptools>=84", "wheel", "ionbus-build>=1.1.0.0,<2"]
build-backend = "ionbus_build.backend"
```

Declare `version` dynamic. The backend delegates the public PEP 517 and
PEP 660 hooks to setuptools. A context variable activates the registered
`setuptools.finalize_distribution_options` hook only for that call and
that project root. Reset it even when setuptools raises. Unrelated builds
can load the entry point without reading any project files.

Resolve the version before selecting files. Apply the package mapping
and build commands before automatic discovery. Reject competing version
and discovery configuration, including setuptools `data-files` and
`script-files`. Reject root `setup.py`, `setup.cfg` and `MANIFEST.in`
before delegation. Only extracted sdists with versioned `PKG-INFO`
and no `.git` may contain setuptools' generated `setup.cfg` with the
default `[egg_info]` values. Preserve legacy setuptools behavior.

Require plugin execution for metadata preparation and artifact builds.
Dependency discovery may return requirements without invoking the plugin.
Always validate the project and reset the hook context.
The backend supports flat and single-package `src/` layouts. Keep
Python 3.11+ for builds and preserve consumer runtime minimums.

### Legacy setuptools configuration

Existing projects using `setuptools.build_meta` can retain their script.
IonBus Build itself uses the bootstrap script to load the local helper
without requiring a previously installed copy.

In `setup.py`, pass the version to the existing package configuration.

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

IonBus packages generate `_version.py` beside the root `pyproject.toml`.
Commit these ignores before the first import or build so generated files
do not trigger dirty versions between setuptools calls.

```gitignore
/_version.py
__pycache__/
*.egg-info/
/build/
/dist/
```

Include the generated version file in both
the wheel and source distribution. External projects can set
`version_file` to a path relative to their project root and ignore
that path instead.
Use `tomllib` to read
`[project].name` and the version settings in section 5. Python 3.11+
builds need no duplicate prefix or distribution name in `setup.py`.

### Version resolution in order of precedence

1. Read only the override for this distribution, as defined below.
2. Accept Conda's `PKG_VERSION` only when the normalized `PKG_NAME`
   matches the current distribution.
3. Treat the project as a Git checkout only when its resolved root
   equals the resolved result of `git rev-parse --show-toplevel`. This
   includes Git submodules. Reject ambiguous matches. Use the exact tag
   on HEAD without its configured prefix only if the tree is clean.
4. Outside a project checkout, require the unpacked sdist's `PKG-INFO`.
   Ignore tags from any enclosing repository.
   Never reuse a stale generated version in a development checkout.
5. In a dirty or untagged checkout, derive a development version from
   the nearest reachable release. Ignore commit markers. Increment the
   last numeric component for a stable tag or the RC number for an RC.
   Append the commit distance and abbreviated Git hash. At a dirty tag
   the distance is zero. Append `.dirty` to the local segment whenever
   Git reports changes, including untracked files. For example, edits at
   `1.2.3.4` yield `1.2.3.5.dev0+gabc123.dirty`. This permits local builds
   and editable installs without relaxing the release clean-tree check.

| Previous tag | After three commits |
| --- | --- |
| `1.2.3` | `1.2.4.dev3+gabc123` |
| `1.2.3.4` | `1.2.3.5.dev3+gabc123` |
| `1.2.3rc2` | `1.2.3rc3.dev3+gabc123` |

If no source yields a version, raise `VersionNotFoundError`. Never
substitute `0.0.0` or raw Git output. Validate the result before writing
it. Keep `get_version` stable for identical inputs across the supported
0.x and 1.x releases.
The base library validates supported forms with the standard library.

### One version for Python and Conda

The release tool exports `IONBUS_BUILD_VERSION_<DIST>` to its build
subprocesses. Form `<DIST>` by uppercasing the distribution name and
replacing each run of hyphens, dots or underscores with one underscore.
For example, `ionbus-fintech` uses `IONBUS_BUILD_VERSION_IONBUS_FINTECH`.
A dependency built from source ignores another project's override.
Migrated projects ignore unscoped `IONBUS_BUILD_VERSION` and
`GIT_DESCRIBE_TAG` values.

Resolve the version before rendering the Conda recipe. Supply the same
scoped variable to output discovery and the actual build. The recipe
reads it directly and fails if it is missing, empty or invalid. For
example, fintech's recipe can use this required lookup.

```jinja
{% set version = environ["IONBUS_BUILD_VERSION_IONBUS_FINTECH"] %}
package:
  name: ionbus-fintech
  version: "{{ version }}"
```

Conda derives `PKG_VERSION` from that recipe. The package build can
then consume the matching value without consulting Git again. Use the
base distribution's version for every output of a multi-output recipe.
Remove the old Git-variable fallback as each repository migrates.

## 3. Git APIs, version policies and compatibility

Keep `auto_generate_tag` exclusively in IonBus Utils without deprecation.
Document all three calculation functions and the policy objects below
as public APIs with compatibility across supported 0.x and 1.x releases.
IonBus Utils can then call the shared calculator directly without importing
private functions.

```python
# Existing callers
from ionbus_utils.git_utils import auto_generate_tag, get_latest_tag

# Standalone users
from ionbus_build.tags import (
    next_version,
    next_version_from_components,
    next_version_from_git,
)
```

Keep the existing Git functions available through
`ionbus_utils.git_utils.base_git` and
`ionbus_utils.git_utils`. Use thin wrappers where necessary to preserve
parameter names, positional arguments, defaults, return values and
exceptions. Keep unrelated Git utilities in IonBus Utils.

Preserve the existing command and its flags.

```bash
python -m ionbus_utils.git_utils.auto_tag .
```

The legacy command creates an annotated tag and pushes tags by default.
Keep that behavior, including `--name-only`, `--debug` and
`--throw-on-failure`. The new release command keeps tags local by default.
Both commands can share the calculation without sharing push behavior.

### Public API in `ionbus_build.tags`

```python
from __future__ import annotations

from pathlib import Path


def next_version(
    previous_version: str,
    subject: str,
    *,
    policy: VersionPolicy = DEFAULT_POLICY,
) -> str:
    ...


def next_version_from_components(
    release: tuple[int, ...],
    prerelease_number: int | None,
    subject: str,
    *,
    policy: VersionPolicy = DEFAULT_POLICY,
) -> str:
    ...


def next_version_from_git(
    repo_dir: str | Path = ".",
    *,
    policy: VersionPolicy = DEFAULT_POLICY,
) -> str:
    ...
```

`next_version` parses a string and delegates to the public
`next_version_from_components` calculator. Both are pure functions.
For example, these calls both return `"1.3.0.0"`.

```python
next_version("1.2.3.4", "Improve caching #minor")
next_version_from_components(
    release=(1, 2, 3, 4),
    prerelease_number=None,
    subject="Improve caching #minor",
)
```

`next_version_from_git` discovers the previous version, reads the subject
with `git log -1 --format=%s` and delegates to `next_version`. None of the
three functions creates or pushes tags.

### Version policy

Expose an immutable `VersionPolicy` and two public presets through
`ionbus_build.tags`. Use `str, Enum` for Python 3.9 compatibility.

```python
from dataclasses import dataclass
from enum import Enum


class VersionRules(str, Enum):
    STANDARD = "standard"
    LEGACY = "legacy"


class MarkerMatching(str, Enum):
    EXACT = "exact"
    PREFIX = "prefix"


class UnknownMarker(str, Enum):
    RAISE = "raise"
    IGNORE = "ignore"


@dataclass(frozen=True)
class VersionPolicy:
    rules: VersionRules = VersionRules.STANDARD
    tag_prefix: str = ""
    marker_matching: MarkerMatching = MarkerMatching.EXACT
    unknown_markers: UnknownMarker = UnknownMarker.RAISE
    ignore_issue_references: bool = True


DEFAULT_POLICY = VersionPolicy()
LEGACY_POLICY = VersionPolicy(
    rules=VersionRules.LEGACY,
    marker_matching=MarkerMatching.PREFIX,
    unknown_markers=UnknownMarker.RAISE,
    ignore_issue_references=False,
)
```

Use `policy.rules` to select trailing PR number handling, permitted
component counts for increments, increment mapping and RC behavior.
Never branch on `policy is LEGACY_POLICY`. A copy made with
`dataclasses.replace(LEGACY_POLICY, tag_prefix="v")` retains all
legacy calculation rules. Only the prefix used for Git discovery and string
parsing changes.
IonBus Utils passes `policy=LEGACY_POLICY` to
`next_version_from_components` after parsing the previous tag.

### Git discovery for the new API

Filter both annotated and lightweight tags by the configured prefix
and full version grammar. Ignore unrelated tags such as `reviewed`.
For automatic calculation or new tag creation, one matching tag on
HEAD raises `AlreadyTaggedError`. Multiple matching tags on HEAD are
ambiguous and raise `VersionConflictError`. Building an existing tagged
release requires exactly one matching tag on HEAD.

Use the nearest reachable matching tag in Git history, following
`git describe --tags` semantics. A maintenance branch can advance from
`1.8.3.2` to `1.8.3.3` even when another branch has reached `2.0.0.0`.

1. Run `git describe --tags --abbrev=0`. For a configured prefix, add
   a coarse `--match` filter such as `--match 'v*'`.
2. Validate the returned tag in Python against the prefix and full
   grammar. If it fails, append `--exclude <rejected-tag>` and retry,
   retaining all previous exclusions and the original prefix filter.
3. Stop at the first valid tag. Raise `NoPreviousTagError` when no
   matching reachable tags remain. Report genuine Git failures as
   `GitCommandError`. A nonzero exit alone cannot distinguish the two.

### Duplicate versions and release ordering

Use `packaging.version.Version` in the release command for comparison.
Keep the original component count for increment calculations. Compare
a proposed new release against all local release tags, including tags
on other branches. Include bare numeric tags, conventional `v` tags and
the configured prefix when detecting collisions, even if normal version
discovery selects only one prefix. Ignore unrelated tags.

Reject an existing tag name or an equivalent release with
`VersionConflictError`. For example, `v1.2.3`, `1.2.3` and `1.2.3.0`
collide. Equality is never a downgrade. This check applies to creating
a new release. A later build or upload can reuse its own verified tag.

### Separate legacy behavior from new defaults

| Case | Existing IonBus Utils API | IonBus Build defaults |
| --- | --- | --- |
| Marker matching | Preserve case-insensitive prefix matching, including `#include` as `#Inc` and `#Production` as `#Prod`. | Match whole markers case-insensitively, including `#bugfix`. |
| Unknown hashtags | Raise for `fixes #123 in parser`. Strip a trailing PR number such as ` #45`. | Ignore numeric issue references such as `#123`. Raise on unknown words such as `#minr` or `#include` by default. Allow configuration. |
| Conflicting version markers | Raise `RuntimeError` as intended. | Raise `VersionConflictError`. |
| Three-part versions | Preserve the `RuntimeError` for `#bugfix` on `1.2.3`. | Support a three-part mapping where `#bugfix` increments the patch component. |
| Git lookup | Preserve `None` when `get_latest_tag` receives empty output from a failed lookup. | `next_version_from_git` raises `NoPreviousTagError` for a missing tag and `GitCommandError` for Git failures. |
| Publishing tags | The legacy CLI runs `git push --tags`. | Push the release tag only with `--push`. |

**One intentional correction.** Conflicting markers such as `#minor #bugfix`
currently cause an accidental `AttributeError` because the diagnostic reads
`TagVersion.Name`. Use the enum member's `.name` and test for the intended
`RuntimeError` with both conflicting markers identified.

Keep `num_prev_commits` in both legacy signatures. The current
`auto_generate_tag` ignores it, while `get_latest_tag(use_log=True)`
uses it to limit the log search.

### Standard markers and merge commits

Match whole markers case-insensitively in the HEAD subject. The complete
standard vocabulary is below. Aliases select the same action.

| Action | Markers |
| --- | --- |
| Major | `#major` |
| Minor | `#minor` |
| Incremental | `#inc`, `#incremental` |
| Bugfix | `#bugfix`, `#bug`, `#fix`, `#patch` |
| Release candidate | `#rc` |
| Promotion | `#prod`, `#production` |

Ignore numeric references including `#45` and `(#45)` by default.
Both `Improve caching #minor #45` and `Improve caching #minor (#45)`
select a minor increment. Preserve the legacy distinction between a
trailing bare PR number and a parenthesized reference.

When automatically calculating from a merge commit with no recognized
marker, warn that only the merge subject is considered. Report the
default increment or RC progression in both normal and dry runs.
Never infer a marker from merged branch history.

### Version increments for the new API

| Marker | From `1.2.3` | From `1.2.3.4` |
| --- | --- | --- |
| `#major` | `2.0.0` | `2.0.0.0` |
| `#minor` | `1.3.0` | `1.3.0.0` |
| `#inc` | `1.2.4` | `1.2.4.0` |
| `#bugfix` or `#patch` | `1.2.4` | `1.2.3.5` |
| No marker | `1.2.4` | `1.2.4.0` |
| `#rc` | `1.2.4rc1` | `1.2.4.0rc1` |
| `#minor #rc` | `1.3.0rc1` | `1.3.0.0rc1` |
| `#bugfix #rc` | `1.2.4rc1` | `1.2.3.5rc1` |

Automatic increments require exactly three or four numeric components.
Raise `InvalidTagError` for any other count, including `1.2` and
`1.2.3.4.5`. Explicit versions and build-time version retrieval can
accept other valid component counts. A subject containing only an issue
reference follows the no-marker rule.

### Release candidates and promotion

On a stable version, `#rc` applies the selected or default increment and
appends `rc1`. During an RC cycle the numeric release stays fixed.

| Marker | From `1.2.3rc2` | From `1.2.3.4rc2` |
| --- | --- | --- |
| No marker | `1.2.3rc3` | `1.2.3.4rc3` |
| `#rc` | `1.2.3rc3` | `1.2.3.4rc3` |
| `#prod` | `1.2.3` | `1.2.3.4` |

The new policy raises `VersionConflictError` for `#rc` and `#prod`
together, for `#prod` on a stable release, or for any explicit increment
marker during an RC cycle. Preserve the existing legacy behavior,
including its handling of ignored increments during an RC cycle.

### Explicit versions and downgrades

Use `--tag --version X` for the first release without a prior tag.
Accept either a bare version or a version with the configured prefix.
Apply that prefix exactly once when constructing the Git tag.
Use `--version` to leave an RC cycle without promoting it first. For
example, from `1.2.3rc2`, either `--version 1.3.0` or
`--version 1.3.0rc1` bypasses automatic marker calculation.

Compare the requested version with the nearest reachable release using
numeric version ordering, with RCs preceding the corresponding final
release. Reject a downgrade with `VersionConflictError` by default.
Require both an explicit `--version` and `--allow-downgrade` to proceed.
Reject the flag on its own. For example, to rehearse a downgrade from
`1.2.3.5` to a previously unused `1.2.3.4`, run

```bash
ionbus-build release all --tag --version 1.2.3.4 --allow-downgrade --dry-run
```

The override relaxes only the ordering check. Keep format, branch,
clean-tree, HEAD and duplicate-tag checks in force. Never overwrite
an existing tag.

### Parse each tag once

The new API uses a standard-library parser with the default grammar
`N(.N)*(rcN)?`, where each `N` is a sequence of decimal digits. Allow
projects to configure a prefix such as `v`. This grammar applies to Git
tags. Generated development versions may include a distance and hash.

`next_version` always uses this parser. Selecting `VersionRules.LEGACY`
changes the calculation rules without expanding the string grammar.
For example, `next_version("1.2.3a1", "Update", policy=LEGACY_POLICY)`
raises `InvalidTagError`. The legacy wrapper can parse that
alpha tag and call
`next_version_from_components((1, 2, 3), 1, "Update", policy=LEGACY_POLICY)`,
which returns `"1.2.3rc2"`.

The legacy wrapper parses exclusively with `packaging.version.Version`.
Invalid input already raises `packaging.version.InvalidVersion` directly.
Pass the parsed release tuple, optional pre-release number, commit subject
and policy into the shared calculator. Pass the number for any pre-release
letter, including zero. Use `None` when there is no pre-release. The
legacy calculation ignores the letter, post-release suffix and epoch.

Capture these legacy results with no marker in the commit subject.

| Previous tag | Next version | Reason |
| --- | --- | --- |
| `v1.2.3` | `1.2.4` | The legacy parser accepts the prefix. |
| `1.2.3a1`, `1.2.3b1`, `1.2.3rc1` | `1.2.3rc2` | Each pre-release number advances to the next RC. |
| `1.2.3.post1` | `1.2.4` | The post-release number is ignored. |
| `1!2.0.3` | `2.0.4` | Only the release tuple survives. |
| `1!2.0` | `RuntimeError` | The tuple `(2, 0)` lacks a third component. With `#minor` the result is `2.1`. |

The legacy increment accepts any component count containing the
requested position. Zero each component to its right. Include these
additional characterization cases.

| Previous | Subject marker | Legacy result |
| --- | --- | --- |
| `1.2.3.4.5` | None | `1.2.4.0.0` |
| `1.2.3.4.5` | `#bugfix` | `1.2.3.5.0` |
| `1` | `#major` | `2` |
| `1.2` | `#major` | `2.0` |
| `1.2.3.4` | `#prod` | `1.2.4.0` |
| `1.2.3.4rc2` | `#major` | `1.2.3.4rc3` |

Test discovery separately. The legacy `git describe` path takes the text
before the first hyphen, so `1.2.3-rc1` reaches the parser as `1.2.3`.

### Exceptions for the new API

```python
class IonBusBuildError(Exception):
    pass


class GitCommandError(IonBusBuildError):
    pass


class InvalidTagError(IonBusBuildError, ValueError):
    pass


class UnknownMarkerError(IonBusBuildError, ValueError):
    pass


class VersionConflictError(IonBusBuildError, RuntimeError):
    pass


class VersionNotFoundError(IonBusBuildError, RuntimeError):
    pass


class NoPreviousTagError(IonBusBuildError, RuntimeError):
    pass


class AlreadyTaggedError(IonBusBuildError, RuntimeError):
    pass
```

Callers can catch all IonBus Build errors through `IonBusBuildError`.
Use `InvalidTagError` for malformed tags or unsupported component counts,
`UnknownMarkerError` for unrecognized markers such as `#minr`, and
`VersionConflictError` for incompatible markers or release states.

The IonBus Utils wrapper translates two calculator errors into
`RuntimeError` and preserves their legacy messages.

| Calculator error | Example legacy message |
| --- | --- |
| `UnknownMarkerError` | `Unknown tag #123 found` |
| `InvalidTagError` for insufficient components | `Version [2, 0] is too short` |

Limit the second translation to insufficient components. Malformed
legacy input still raises `packaging.version.InvalidVersion` during parsing.

## 4. Release command

```bash
ionbus-build release all --tag --dry-run
```

- Keep the existing modes and flags (`all`,
  `build`, `send`, `build-pip`, `send-pip`, `build-conda`, `send-conda`,
  `--tag`, `--push`, `--any-branch`, `--allow-dirty`). Consumers call
  `ionbus-build release` directly. The bootstrap wrappers in IonBus Build
  itself invoke the checkout with `python . release`.
- Check that Python belongs to the active environment. Require a clean
  tree on `main` by default. Allow `--any-branch` to override the branch
  check. Restrict `--allow-dirty` to local `build-conda` without `--tag`.
- With `--tag`, calculate the next version or use `--version` as described
  in section 3. Create an annotated local tag and verify it on HEAD.
  If verification fails after creation, report the tag and show
  `git tag -d <tag>` for manual recovery. Never delete it automatically.
  Without `--tag`, use the existing verified release tag. Recheck the
  release version before each build or upload.
- A read-only dry run reports the active
  environment, tool version, branch, working tree status, current and
  proposed versions, expected artifact names, planned commands and
  destinations. It separates checks that passed from checks that need a
  future build. It never creates tags, cleans directories, builds or
  uploads. Report independent blockers together and mark checks that
  require a missing version as skipped.
- Keep package-specific tests outside the tool until a workflow needs
  hooks.

### Remote and credential preflight

Local builds can run offline. Without `--push`, before any publishing mode (`all`, `send`,
`send-pip` or `send-conda`), verify that the release commit is reachable
from the current remote release branch. Default to `origin/main`. Query
the remote for the current tip and verify ancestry against that commit.
A stale local tracking reference alone is insufficient. If the tip is
unavailable locally, report that a fetch is needed. Dry runs never fetch
or modify refs.

With `--any-branch`, verify the current branch against the same branch
on the remote. Fail closed on detached HEAD or unknown ancestry unless
`--allow-unpushed` explicitly waives the ancestry check. Display the
bypass prominently. Always check remote tags for equivalent versions
before publishing, even when ancestry is waived. Permit an existing
remote tag only when reusing that exact name on the same commit. Compare
the peeled commit of annotated tags. Do not fetch or prompt for SSH
credentials. Report remote status in publishing dry runs. By default,
print the manual push command after publication.

Maintain the shared release instructions in
[Build and publish](README_RELEASE.md#build-and-publish). Migrated repositories
link there and document their own prerequisites locally.

Accept `--push` only with `all` or a send mode. Reject `--allow-unpushed`
in combination with it. Check the live branch and tags during preflight
and again after verifying artifacts and credentials. When needed, push
the exact release commit to the current branch by full refspec with
`--no-follow-tags`. Allow branch creation or fast-forward only. Verify
remote reachability before every upload. On upload failure leave the
branch in place and skip the tag push. After all requested uploads
succeed, recheck HEAD, the local tag and remote state. Push just the
release tag with a fully qualified refspec and `--no-follow-tags`.
A dry run only prints the plan. If pushing fails, return a failure status
and print the command to retry without repeating successful uploads.

Check credential availability before uploading. For PyPI, report whether
a token or keyring credential was found and label upload authorization
unverified. For Anaconda.org, run `anaconda whoami` against the target
service and report the authenticated identity separately from the
destination account. A successful login alone cannot establish write
access to the target. Never print credentials, including in dry runs.

### Publication order and recovery

1. Validate the environment, repository and remote. Build all requested
   distributions when the mode includes builds.
2. Check all requested artifacts, upload tools and credentials before the
   first upload. Stop if any required check fails.
3. Upload the verified Conda outputs to Anaconda.org first when requested.
4. Upload the verified wheel and source archive to PyPI when requested.
   PyPI reserves uploaded filenames even after deletion.

If any upload fails, report each completed and outstanding artifact.
Never remove or replace a published artifact automatically. Use
`send-pip` or `send-conda` to recover an outstanding destination after
reviewing the remote state. A partially completed destination requires
checking which files succeeded before retrying.

### Artifact handling

Python and production Conda builds each use a fresh `git checkout-index`
export. Run Conda rendering and building in the same exported tree,
with `--croot` outside that tree. Recipes using `source.path: ..` see
only tracked inputs. Local `build-conda --allow-dirty` uses the working
tree. Recipes using a verified sdist retain that explicit input.

- Initially support pure-Python `py3-none-any` wheels only.
- For Python builds use `python -m build` with the existing setuptools
  fallback. Select the exact wheel and source archive for the distribution
  and version. Accept either hyphenated or underscored source archive
  names and reject ambiguity. Verify the wheel's runtime version, both
  archives' metadata and the Conda package identity before publication.
- **Conda builds in temporary storage.** Use a fresh directory under the
  system temporary directory for each build, with an override for long
  Windows paths. Keep build trees outside the repositories and their
  parent workspace. Pass the same `--croot` when finding the output path
  and when building. Copy the verified package to `dist/conda/<subdir>/`
  before cleaning up. A later `send` or `send-conda` verifies and uploads
  that saved package. Cleaning Python build output leaves `dist/conda/`
  alone. Reserve `dist/conda-local/` for `--allow-dirty` builds. Exclude
  this directory from all upload searches.

### Flapi's multi-output Conda recipe

Treat `example_flapi_server/ionbus_flapi` as its own Git project when
checked out as a submodule. Use its tags independently of the example
server. Use the shared setuptools 84 build minimum.

For Flapi, pass the verified source archive's local file URI through
`CONDA_SOURCE_SDIST_URL`. Verify and retain all six Conda outputs under
`dist/conda/<subdir>/` before cleaning up the temporary build directory.
The recipe produces `ionbus-flapi` and five variants with suffixes
`-flask`, `-flask-dash`, `-fastapi`, `-robyn` and `-all`. Keep the
expected names in the consuming project's configuration. Require one
archive per expected name at the release version. Test that a missing,
duplicate or mismatched output blocks the entire combined upload.

## 5. Configuration

Use `[tool.ionbus-build]` in `pyproject.toml`. Outside projects default
to the `conda-forge` channel with no Anaconda account. Skip Conda steps
when there is no recipe. Projects can use the standard marker rules or
supply an explicit version. Set dependency channels and the upload account
independently, as shown for an IonBus project below.

```toml
[tool.ionbus-build]
# File selection defaults. Generated projects show include_readmes.
include_readmes = true
include_extensions = []
include_files = []
exclude_directories = []
exclude_files = []

# Optional overrides for a hypothetical example-tools distribution.
import_name = "example_tools"
conda_recipe = "conda-recipe"
conda_channels = ["conda-forge", "ionbus"]
anaconda_user = "ionbus"
conda_outputs = ["example-tools"]
branch = "main"
remote = "origin"

# Optional. These values show the standard defaults.
[tool.ionbus-build.version]
tag_prefix = ""
rules = "standard"
marker_matching = "exact"
unknown_markers = "raise"
ignore_issue_references = true
```

`branch` and `remote` default to `main` and `origin`. `conda_outputs`
defaults to the distribution name alone. List every package produced
by a multi-output recipe. `import_name` identifies the Python package
for wheel verification.

Map the version table keys directly to `VersionPolicy` fields. Accept the enum values
from section 3 and reject unknown keys or invalid values. Setting only
`rules = "legacy"` changes the calculation rules. The full legacy preset
also changes marker matching and issue handling. Both the CLI and
`get_version` use the same prefix. The runtime Git APIs accept an
explicit policy and require no TOML reader.

Read the distribution name from `[project].name`. Derive the import name
by replacing hyphens with underscores and allow an explicit override.
Strip the configured prefix from the verified Git tag to obtain the
package version. Check each artifact against that version.

## 6. Bootstrapping and dependencies

Build and release `ionbus-build` from its own checkout without a dependency
on an installed copy of itself. Print the resolved implementation path.
Test this with an older version installed and with none installed.

Prefer Conda packages from `conda-forge` and `ionbus`, including in Pixi
environments. Keep the release dependencies in the
[Conda recipe](conda-recipe/meta.yaml) and recommend `ionbus-build-release`
in the [Quick start](README.md#quick-start). Omit version ranges from installation
commands. Declare `ionbus-build>=1.1.0.0,<2` for generated consumer builds.
Versions 0.1.0.0 through 1.0.0.0 push only the tag. The pip alternative
uses the `release` extra.

Installing `ionbus-utils` must automatically install the base
`ionbus-build>=0.0.1.0,<2` package. Declare it in Python runtime requirements
and the Conda recipe's `run` requirements. Build requirements and Conda
`host` requirements alone cannot support callers after installation.

- Keep `ionbus-build` independent of `ionbus-utils`. Its initializer and
  tag module must run on Python 3.9+ using only the standard library.
- Keep fintech's direct runtime requirement of `ionbus-utils>=1.4.0.0`.
  Packages that only use IonBus Build during builds need it in
  `[build-system].requires` and Conda `host` only.
- Reserve `ionbus-build-release` and the pip extra `ionbus-build[release]`
  for release environments running Python 3.11+.
  Ordinary Git API users should never need Twine or the release extra.

Use the published package in every consuming repository. Document the
minimum release tool version in each development environment and link
each repository's `RELEASING.md` to the shared guide in IonBus Build.

## 7. Tests

Start with characterization tests in IonBus Utils before creating the
new package. Run them against the existing code and record the conflicting
marker bug separately. After migration, rerun them through both legacy
import paths. Test the new API against its own defaults from section 3.
Exercise every row of the increment, RC and legacy parsing tables. Test
`#patch` in both formats, whole-marker case handling, unsupported counts,
all rejected RC transitions and the specific exceptions above.
Assert the two translated legacy exception types and messages. Compare
string and component calculations under the same policy only for inputs
accepted by both parsers with the configured prefix. Separately test
legacy-only strings through the wrapper and verify that the new parser
rejects them even with legacy calculation rules. Copy `LEGACY_POLICY`
with `replace` and verify that changing the prefix preserves all four
legacy behaviors.

Use real temporary Git repositories for characterization and Git lookup
tests. The legacy parser expects a closing parenthesis and a space
after Git decorations.
Mocking an undecorated line can silently skip every marker. Include a
`#minor` case whose result visibly differs from the default increment.
Cover annotated and lightweight tags, detached HEAD, multiple commits
since a tag, missing tags, unrelated tags, one or multiple version tags
on HEAD, configured prefixes, maintenance branches, merges and Git
command failures. Include multiple consecutive invalid tags to exercise
cumulative exclusions and a history with no valid tags to exercise
exhaustion. Test explicit exits from RC cycles, rejected and
authorized downgrades, a missing explicit version and a duplicate tag
on another branch even with the override enabled.

Mock legacy pushes in CLI tests. Assert the exact legacy push command
`git push --tags` and verify that `--name-only` neither tags nor pushes.
Use local bare remotes to verify opt-in release pushes, including failed
uploads, failed pushes, same-named branches and unrelated local tags.

Build once on Python 3.11+ and install the resulting wheels and Conda
packages in separate Python 3.9 and 3.10 environments. Exercise all four
runtime-compatible projects and their submodule imports without generated
version files. Verify that installing IonBus Utils pulls in the base
IonBus Build package and that Git tag calculation works without the
release extra. Include Fast Persist's `StorageKeys` import to exercise
its `StrEnum` fallback. Import Flapi from its submodule without a
generated version file and check the `"unknown"` fallback.

On Python 3.9 and 3.10, verify that `get_version()` and IonBus Build commands
report the Python 3.11 minimum before loading build dependencies. Check
for a nonzero CLI exit without a traceback. On Python 3.11+, build a
wheel from an unpacked source archive without Git and verify the version.
Exercise the release dry run in a configured environment.

Keep shared release tests in IonBus Build, including a missing Conda
artifact blocking a combined upload. Retain a small integration test in
each consumer for its configuration, package name and artifact names.

Test version resolution from isolated source archives without Git,
Conda builds, exact tags and untagged checkouts on Python 3.11+.
Check for stale artifacts, inconsistent metadata and unintended
side effects during dry runs. Verify that a later upload can find the
saved Conda artifact after temporary build cleanup.

### Regression cases for release safety

- Build a clean tagged project twice. Both builds must have the tagged
  version and leave no tracked changes or untracked files in Git status.
- Place ignored files beside tracked inputs. Check both Conda render and
  build use only exported sources for releases and see local edits with
  `--allow-dirty`.

- Verify all aliases, parenthesized and bare PR numbers, unknown
  hashtags, and warnings on unmarked merge commits.
- Check that equivalent versions on other branches fail even with
  `--allow-downgrade`. Allow rebuilding the verified current release.
- Build two distributions in the same environment. Confirm that neither
  inherits the other's scoped version or a mismatched Conda version.
  Verify that a missing scoped override fails Conda recipe rendering.
- Unpack an sdist inside a differently tagged repository. Verify its
  bundled metadata, both archives' version files and the resulting wheel.
  Cover stable and RC development versions and missing version sources.
- Simulate stale tracking refs, unpushed commits, offline local builds
  and explicit remote overrides. Verify credential redaction and manual
  tag-push instructions.
- Mock both destinations. Assert Conda-first ordering, no PyPI upload
  after any Conda failure, no automatic deletion, and full preflight
  of Flapi's six outputs before any upload.

## 8. Migration status

Completed work includes the legacy Git characterization tests, the shared
CLI, bootstrap publication to PyPI and Conda, installation checks, and
migration of Utils and Fast Persist. The remaining integrations are:

1. Migrate fintech. Keep integration coverage and retire the local
   release helper once shared checks pass.
2. Migrate parquet cache. Remove the fixed environment, scraped tag
   output and wildcard uploads.
3. Migrate Flapi. Preserve its source archive input and multi-output
   checks, remove the fixed environment and use `"unknown"` when an
   unbuilt checkout has no generated version.

## To-do

- [ ] Support optional Conda `noarch: python` variants for a single package
  name and version. Build both with Python 3.11+ and setuptools 84+.
  Use distinct build strings so Conda can select `legacy_0` for Python
  3.9–3.10 with backports and `modern_0` for Python 3.11+ without them.
  Validate every expected variant before uploading, rejecting missing,
  duplicate or unexpected builds. Test installation on both sides of the
  boundary. Keep one PyPI wheel with conditional dependencies.

## Publication metadata

Use the MIT license. Include the license and README in distributions.
Keep internal design and review documents in the repository.
