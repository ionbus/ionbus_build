# IonBus Build

Calculate versions from commit subjects and resolve build metadata.
See the [design](https://github.com/ionbus/ionbus_build/blob/main/ionbus_build_design.md)
for the planned release workflow.
The release CLI currently supports read-only previews.

```python
from ionbus_build.tags import next_version

assert next_version("1.2.3.4", "Improve caching #minor") == "1.3.0.0"
```

The tag API targets Python 3.9+. Building requires Python 3.11+.
Run `python -m pytest -q` from the checkout. The reference tests use
IonBus Utils when available. The package itself has no runtime dependencies.

Tests and CLI previews work under any checkout name. For Pyright and ty,
use a checkout named `ionbus_build` so both can resolve the flat package
from its parent directory.

For a local build before the first tag, set a package-specific development
version for the build process.

```bash
IONBUS_BUILD_VERSION_IONBUS_BUILD=0.0.1.0.dev0+g0000000 python -m build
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

In each consuming repository, ignore the generated version file at the
path passed to `get_version()`. For example, use `/_version.py` for the
default or `/src/example_package/_version.py` for that nested layout.
Otherwise the first build can make subsequent builds appear dirty.

## Preview a release

Use an active Python 3.11+ environment with the release extra installed.
Run `python .` at the checkout root, regardless of the directory name.
For a commit already tagged, preview the existing version as follows.

```bash
python . release build --dry-run
```

On the next untagged commit, preview the automatic increment. A subject
without a version marker advances `0.0.0.0` to `0.0.1.0`.

```bash
python . release all --tag --dry-run
```

For a repository with no previous tags, use an explicit starting version
such as `--tag --version 0.0.1.0`. Versions below 1 are supported.

After installation, use `ionbus-build release` from the consuming project.
Use `--tag` alone for automatic increments after the first release. Omit
`--tag` to plan a build or upload of the existing tag on HEAD.

```bash
ionbus-build release build --tag --dry-run
ionbus-build release send --dry-run
```

All modes require `--dry-run`. A blocked check returns a nonzero status.
Local build previews work offline. Publishing previews query the current
remote tip and tags without fetching. They check that the branch contains
HEAD and that the remote has no conflicting release. They report
expected artifacts and pending checks. A successful preview does not
verify upload permissions or archive metadata. No command creates tags,
cleans directories, builds, pushes or publishes.

The default release branch is `main` on `origin`. Set `branch` and `remote`
in `[tool.ionbus-build]` to change them. The `ionbus` profile defaults to
`conda_recipe = "conda-recipe"`, `conda_channels = ["ionbus", "conda-forge"]`
and `anaconda_user = "ionbus"`. List multi-output names in `conda_outputs`.
Combined modes skip Conda when the recipe is absent. Use the optional
`[tool.ionbus-build.version]` table for the policy in the design.

## Release safeguards

- With a configured prefix such as `v`, both `--version 1.2.3` and
  `--version v1.2.3` plan the tag `v1.2.3`.
- `--any-branch` checks the current branch against its namesake on the
  configured remote. `--allow-unpushed` waives ancestry verification only.
  Publishing previews still require a live remote tag check.
- A matching published Git tag is accepted only when reusing the same
  tag on the same commit. Equivalent spellings block a new release.
- `build-conda --allow-dirty` reserves `dist/conda-local/` for local
  test packages. Upload plans search only `dist/conda/`.
- All other release previews require a clean tree.
- Outside Git, unpacked source archives need `PKG-INFO` unless
  an explicit package-specific override or matching Conda version applies.

Wheel planning currently supports pure-Python `py3-none-any` wheels only.

## License

MIT. See [LICENSE](https://github.com/ionbus/ionbus_build/blob/main/LICENSE).
