# IonBus Build

**Build Python packages for pip and Conda with one command.** IonBus Build
creates a wheel and source archive for PyPI alongside a Conda package.
Both builds share a Git version and use `pyproject.toml` as the
**single source of truth** for packaging. New projects use
[`ionbus_build.backend`](README_SETUP.md#1-declare-the-build-dependency)
to generate the version and select files. Keep `setup.py`, `setup.cfg`
and `MANIFEST.in` out of these projects. You can skip `requirements.txt`
and a hand-written Conda recipe. Use
[Conda overrides](README_SETUP.md#conda-source-files) for differences
between package formats.

By default, **the repository root is the Python package**. Put
`__init__.py` and your modules directly in `example_tools/`. You can
then use it as a Git submodule during development and `import example_tools`
from the parent project without a build or a `src/` directory.

## Quick start

Run `ionbus-build` from your project's Git root with Python 3.11+.[^install]
For a new package, preview the setup, then create the missing files.

```bash
ionbus-build init --conda --requires-python ">=3.9" --diff
ionbus-build init --conda --requires-python ">=3.9"
```

Use your package's actual runtime minimum. Review the generated files,
add runtime libraries to `[project].dependencies` in `pyproject.toml`,
and preview both formats before committing the setup.

```bash
ionbus-build dependencies
ionbus-build show-recipe
```

To [install dependencies alone](README_SETUP.md#where-runtime-dependencies-go)
for a Git submodule, run `ionbus-build dependencies --install`.
Run `ionbus-build check --files` to see what will ship.

## Build and publish

For your [first release](README_RELEASE.md#first-release), choose a starting
version. For subsequent releases, start on a clean `main`. Preview the next
version, then build both formats locally.

```bash
ionbus-build release build --tag --dry-run
ionbus-build release build --tag
```

The build creates a local tag and saves verified packages in `dist/`.
To publish those files without rebuilding, run `ionbus-build release send --push`.

To build **and** publish in one step from an untagged commit, run
`ionbus-build release all --tag --push` instead. This pushes the branch,
publishes the packages, then pushes the release tag. Omit `--tag` if
the current commit already has its release tag.

| Task | Guide |
| --- | --- |
| Set up a project or migrate an existing one | [Package setup](README_SETUP.md) |
| Choose files and see every configuration option | [File selection](README_SETUP.md#choose-installed-files) |
| Choose a version, publish or recover from a failed upload | [Releases](README_RELEASE.md) |
| Integrate a package with a coding agent | [Agent guide](README_AI.md) |

[^install]: Need the build tools? Run `conda install -c conda-forge -c ionbus ionbus-build-release`.
    See [installation options](README_SETUP.md#installation) for Pixi, pip
    or run `python /path/to/ionbus_build check` from a source checkout.

[MIT license](LICENSE)
