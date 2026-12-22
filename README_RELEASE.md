# Building and publishing releases

[Quick start](README.md#quick-start) · [Package setup](README_SETUP.md)

- [Choose the next version](#choose-the-next-release-version)
- [Preview a release](#preview-a-release)
- [Build, publish and recover](#build-and-publish)
- [Understand local versions](#which-version-do-you-need)
- [Check release safeguards](#release-safeguards)

## First release

Automatic versioning needs a previous reachable tag. For a brand-new
project, choose a starting version once. From a clean, committed checkout,
create your first release tag locally using your chosen version.
With that tag on HEAD, preview and build both formats.

```bash
ionbus-build release build --dry-run
ionbus-build release build
```

Inspect `dist/` before [publishing the saved files](#build-and-publish).
For an existing project with missing history, check `git tag --merged HEAD`
and fetch missing history before considering a version override.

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

After [setting up the release tools](README_SETUP.md#installation), choose the command
that matches the state of your project.

| Goal | Command from the consuming repository root |
| --- | --- |
| Calculate a new tag from HEAD | `ionbus-build release build --tag --dry-run` |
| Reuse the tag already on HEAD | `ionbus-build release build --dry-run` |
| Check saved artifacts for an upload | `ionbus-build release send --push --dry-run` |
| Preview a new tag, build and upload | `ionbus-build release all --tag --push --dry-run` |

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

To build and publish together from a clean commit with a prior tag, run

```bash
ionbus-build release all --tag --push --dry-run
ionbus-build release all --tag --push
```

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
  requirements in the active environment. For `ionbus_build.backend`,
  install the helper distribution so setuptools can discover its plugin.
  A source directory on `PYTHONPATH` alone is insufficient. Only legacy
  projects with a script can fall back to `setup.py`. The wheel
  must contain the generated `_version.py`. Configure `import_name` if
  the module name differs from the normalized distribution name.
- **Conda** builds require `conda-build`. See the
  [generated recipe guide](README_SETUP.md#conda-source-files). Set `IONBUS_BUILD_TMPDIR` to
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
in `[tool.ionbus-build]` to change them. By default, builds use the
`conda-recipe` directory and the `conda-forge` channel. Set `conda_channels`
to list dependency sources in priority order. Set `anaconda_user` separately
to choose the upload account. There is no default account. For generated recipes use
`[[tool.ionbus-build.conda.outputs]]` and preview `ionbus-build show-recipe`.
Reserve `conda_outputs` for external recipes.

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

## Working on IonBus Build itself

This repository bootstraps from its own source. It does not declare
itself as a build dependency. See the [test instructions](README_AI.md#maintain-ionbus-build-itself).
Use `./release.sh build --tag --dry-run`
or `release.bat build --tag --dry-run` to preview this checkout. Both
wrappers run `python . release` with the supplied arguments. Bash also
supports the optional `ENV_NAME` override via the local environment runner.
Use the default `ionbus_build` checkout name for Pyright and ty.

For the [Quick start](README.md#quick-start) commands, replace `ionbus-build`
with `python .` to run this checkout instead of an installed release.

See the [agent guide](https://github.com/ionbus/ionbus_build/blob/main/README_AI.md)
for migration and verification steps and the
[design](https://github.com/ionbus/ionbus_build/blob/main/ionbus_build_design.md)
for implementation details and migration status.
