# IonBus Build

Calculate versions from commit subjects and resolve build metadata.
The [design](ionbus_build_design.md) covers the planned release workflow.
The release CLI currently supports read-only previews.

```python
from ionbus_build.tags import next_version

assert next_version("1.2.3.4", "Improve caching #minor") == "1.3.0.0"
```

The tag API targets Python 3.9+. Building requires Python 3.11+.
Run `python -m pytest -q` from the checkout. The reference tests use
IonBus Utils when available. The package itself has no runtime dependencies.

For a local build before the first tag, set a package-specific development
version for the build process.

```bash
IONBUS_BUILD_VERSION_IONBUS_BUILD=1.0.0.dev0+g0000000 python -m build
```

## Preview a release

Use an active Python 3.11+ environment with the release extra installed.
From the root of this checkout, preview the first release using local code.

```bash
PYTHONPATH=.. python -m ionbus_build release all --tag --version 1.0.0 --dry-run
```

After installation, use `ionbus-build release` from the consuming project.
Use `--tag` alone for automatic increments after the first release. Omit
`--tag` to plan a build or upload of the existing tag on HEAD.

```bash
ionbus-build release build --tag --dry-run
ionbus-build release send --dry-run
```

All modes require `--dry-run`. A blocked check returns a nonzero status.
Local build previews work offline. Publishing previews query the current
remote tip without fetching and check that it contains HEAD. They report
expected artifacts and pending checks. A successful preview does not
verify upload permissions or archive metadata. No command creates tags,
cleans directories, builds, pushes or publishes.

The default release branch is `main` on `origin`. Set `branch` and `remote`
in `[tool.ionbus-build]` to change them. The `ionbus` profile defaults to
`conda_recipe = "conda-recipe"`, `conda_channels = ["ionbus", "conda-forge"]`
and `anaconda_user = "ionbus"`. List multi-output names in `conda_outputs`.
Combined modes skip Conda when the recipe is absent. Use the optional
`[tool.ionbus-build.version]` table for the policy in the design.
