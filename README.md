# IonBus Build

Calculate versions from commit subjects and resolve build metadata.
The [design](ionbus_build_design.md) covers the planned release workflow.
Publication commands are still pending.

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
