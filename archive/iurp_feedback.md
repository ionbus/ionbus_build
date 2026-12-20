# Feedback on the shared IonBus Build proposal

Historical review. The [current design](../ionbus_build_design.md)
supersedes these notes.
Put versioning, tag calculation and release orchestration in
`ionbus-build`. Keep the existing Git API in `ionbus_utils` so callers
can upgrade without changing imports, scripts or installation commands.

## 1. Preserve the IonBus Utils Git API (proposal section 3)

Keep `auto_generate_tag` exclusively in IonBus Utils without deprecation.
Document all three calculation functions and the policy objects below
as public APIs with compatibility guaranteed throughout IonBus Build 1.x.
IonBus Utils can then depend on `ionbus-build>=1,<2` and call the shared
calculator directly without importing private functions.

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
`--throw-on-failure`. The new release command should keep tags local.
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
`dataclasses.replace(LEGACY_POLICY, tag_prefix="v")` retains all legacy
calculation
rules. Only the prefix used for Git discovery and string parsing changes.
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

Check the proposed tag name for duplicates across the entire local
repository, including other branches.

### Separate legacy behavior from new defaults

| Case | Existing IonBus Utils API | IonBus Build defaults |
| --- | --- | --- |
| Marker matching | Preserve case-insensitive prefix matching, including `#include` as `#Inc` and `#Production` as `#Prod`. | Match whole markers case-insensitively, including `#bugfix`. |
| Unknown hashtags | Raise for `fixes #123 in parser`. Strip a trailing PR number such as ` #45`. | Ignore numeric issue references such as `#123`. Raise on unknown words such as `#minr` or `#include` by default. Allow configuration. |
| Conflicting version markers | Raise `RuntimeError` as intended. | Raise `VersionConflictError`. |
| Three-part versions | Preserve the `RuntimeError` for `#bugfix` on `1.2.3`. | Support a three-part mapping where `#bugfix` increments the patch component. |
| Git lookup | Preserve `None` when `get_latest_tag` receives empty output from a failed lookup. | `next_version_from_git` raises `NoPreviousTagError` for a missing tag and `GitCommandError` for Git failures. |
| Publishing tags | The legacy CLI runs `git push --tags`. | Never push automatically. |

**One intentional correction.** Conflicting markers such as `#minor #bugfix`
currently cause an accidental `AttributeError` because the diagnostic reads
`TagVersion.Name`. Use the enum member's `.name` and test for the intended
`RuntimeError` with both conflicting markers identified.

Keep `num_prev_commits` in both legacy signatures. The current
`auto_generate_tag` ignores it, while `get_latest_tag(use_log=True)`
uses it to limit the log search.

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

## 2. Use the IonBus profile for IonBus conventions

Keep the default configuration neutral for outside packages. The `ionbus`
profile selects the `conda-recipe` directory, channels
`ionbus` then `conda-forge`, and the `ionbus` Anaconda account.

```toml
[tool.ionbus-build]
profile = "ionbus"
```

Read the distribution name from `[project].name`. Derive the import name
by replacing hyphens with underscores and allow an explicit override.
Strip the configured prefix from the verified Git tag to obtain the
package version. Check each artifact against that version.

## 3. Include a read-only dry run in the first release

```bash
./release.sh all --tag --dry-run
```

Run the read-only checks and report the active Python environment, release
tool version, branch, working tree status, current and proposed versions,
expected artifact names, planned commands and publication destinations.
Distinguish checks that passed from checks that require a future build.
Never create tags, clean directories, build packages or upload files
during a dry run.

## 4. Verify every requested distribution before the first upload

Today, `send` can publish to PyPI before discovering that the Conda
artifact is missing. Apply the same ordering to `send` and `all`.

1. Validate the environment and repository.
2. Build every requested distribution if the mode includes a build.
3. Verify all requested artifacts and check upload tools and credentials.
4. Publish only the exact files that passed verification.

This prevents predictable partial releases. A remote service can still
fail after another service has accepted its upload, so retain the
individual upload modes for recovery.

## 5. Bootstrap IonBus Build from its own checkout

Release `ionbus-build` from its checkout without requiring an installed
copy. Print the resolved module path and test with an older version
installed. IonBus Utils can then use the published package like any
other consumer.

## 6. Make IonBus Utils the runtime exception (proposal section 6)

Installing `ionbus-utils` must automatically install the base
`ionbus-build>=1,<2` package. Declare it in Python runtime requirements
and the Conda recipe's `run` requirements. Build requirements and Conda
`host` requirements alone cannot support callers after installation.

- Keep `ionbus-build` independent of `ionbus-utils`. Its initializer and
  tag module must run on Python 3.9+ using only the standard library.
- Keep fintech's direct runtime requirement of `ionbus-utils>=1.4.0.0`.
  Packages that only use IonBus Build during builds need it in
  `[build-system].requires` and Conda `host` only.
- Reserve `ionbus-build[release]` for release environments running Python
  3.11+. Install Conda tooling separately through Conda or Pixi.
  Ordinary Git API users should never need Twine or the release extra.

### Runtime compatibility and build requirements

Preserve Python 3.9 as the runtime minimum for `ionbus-utils`,
`ionbus-parquet-cache`, `ionbus-fast-persist` and `ionbus-flapi`.
This covers prebuilt
wheels, Conda packages and direct imports from Git submodules with their
runtime dependencies installed. Keep `ionbus-fintech` at Python 3.11+.
Other projects choose their own runtime minimum.

IonBus Utils imports `ionbus_build.tags`, so the base IonBus Build
package also needs `requires-python = ">=3.9"` and a Python 3.9-compatible
Conda runtime. Keep its initializer and Git APIs importable without
loading build tools. A submodule checkout must import without a generated
`_version.py`. Use `"unknown"` if a package exposes `__version__` and
the file is absent. Never calculate a version at import time.

Require **Python 3.11 or later for packaging and every IonBus Build CLI
command**. This covers `get_version()`, builds from source distributions,
local builds,
dry runs and official releases. Check the interpreter before importing
`tomllib` or release-only modules. Build code can read `pyproject.toml`
directly. Keep the CLI launcher importable on older runtimes so it can
explain the minimum version.

Use Python 3.11+ in Conda `host` requirements and retain each package's
runtime minimum in `run`. Utils, Parquet Cache and Fast Persist use
a `# [py<311]` selector for `backports.strenum`. Ensure a `noarch` build
on 3.11+ still supplies the backport on older runtimes. Check the
resulting package dependencies and test the same artifact on both
runtime versions.

## 7. Test compatibility before moving the implementation

Start with characterization tests in IonBus Utils before creating the
new package. Run them against the existing code and record the conflicting
marker bug separately. After migration, rerun them through both legacy
import paths. Test the new API against its own defaults from section 1.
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

Mock pushes in CLI tests. Assert the exact legacy push command
`git push --tags` and verify that `--name-only` neither tags nor pushes.
Verify that the new release command never pushes.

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

## 8. Defer arbitrary pre-release commands

Keep package-specific tests outside the release tool until a concrete
workflow needs configurable hooks.

## 9. Keep Conda build directories in temporary storage

Never create `*-bld` directories in the checkout or alongside the IonBus
repositories. Use a fresh directory under the system temporary directory
for each build. Pass the same `--croot` to Conda when determining the
output path and running the build.

Copy the verified Conda package to `dist/conda/<subdir>/` before cleaning
up the temporary directory. A later `send` or `send-conda` should verify
and upload that saved package without needing the original build tree.
Keep Python build cleanup scoped to Python artifacts so rebuilding the
wheel and source archive preserves the saved Conda package.

### Flapi's multi-output Conda recipe

Treat `example_flapi_server/ionbus_flapi` as its own Git project when
checked out as a submodule. Use its tags independently of the example
server. Keep Flapi's `setuptools>=77.0.3` build requirement.

For Flapi, pass the verified source archive's local file URI through
`CONDA_SOURCE_SDIST_URL`. Verify and retain all six Conda outputs under
`dist/conda/<subdir>/` before cleaning up the temporary build directory.
The recipe produces `ionbus-flapi` and five variants with suffixes
`-flask`, `-flask-dash`, `-fastapi`, `-robyn` and `-all`. Keep the
expected names in the consuming project's configuration. Require one
archive per expected name at the release version. Test that a missing,
duplicate or mismatched output blocks the entire combined upload.

## Migration order

1. Capture the legacy Git behavior in IonBus Utils tests and document the
   intentional correction for conflicting markers.
2. Create IonBus Build and port the tag logic, versioning, fintech release
   helper and shared release tests.
3. Release `ionbus-build` 1.0.0 from its checkout to PyPI and Conda.
4. Verify the published package outside the checkout.
5. Add the runtime dependency and compatibility wrappers to IonBus Utils.
   Verify both installation paths and release IonBus Utils.
6. Migrate fintech, fast persist, parquet cache and Flapi in that order.
   Retain each repository's integration test.
