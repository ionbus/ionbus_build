# IonBus Build

Use Git tags to version Python packages built with setuptools. IonBus
Build gives the wheel, source distribution and generated `_version.py`
the same version. It works with both three-part and four-part versions.

## Add it to your build

Build with Python 3.11 or later. Merge these settings into your project's
`pyproject.toml`, keeping its name and other build requirements. Remove
any fixed `version` when you make it dynamic.

```toml
[build-system]
requires = ["setuptools>=71", "wheel", "ionbus-build"]
build-backend = "setuptools.build_meta"

[project]
name = "example-tools"
dynamic = ["version"]
```

In `setup.py`, supply the version to setuptools. Adjust the path to your
package directory and add that generated file to `.gitignore`.

```python
from setuptools import setup
from ionbus_build.version import get_version

setup(version=get_version(version_file="src/example_tools/_version.py"))
```

Run `python -m build` from the repository root with the `build` frontend
installed. A clean checkout tagged `1.2.3` builds as `1.2.3`. One commit
later the build gets a version such as `1.2.4.dev1+gabc123`. Local edits
add `.dirty` to development versions.

Your package can expose the built version with
`from ._version import __version__` in `__init__.py`. Packages using
IonBus Build only during the build have no runtime dependency on it.

## Calculate the next tag

Install `ionbus-build` to use the standalone tag API on Python 3.9+.
This calculation reads no files and creates no tags.

```python
from ionbus_build.tags import next_version

assert next_version("1.2.3.4", "Fix rounding #bugfix") == "1.2.3.5"
```

For release previews on Python 3.11+, install `ionbus-build[release]`.
The CLI currently supports dry runs only.

See the [setup and versioning guide](https://github.com/ionbus/ionbus_build/blob/main/README.md)
for first builds, prefixed tags, Conda and release previews.
