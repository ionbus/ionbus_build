#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")"
if [[ -n "${ENV_NAME:-}" ]]; then
  runner="$HOME/bin/python_env_management/run_env.sh"
  if [[ ! -x "$runner" ]]; then
    echo "ENV_NAME requires $runner" >&2
    exit 1
  fi
  exec env -u ENV_NAME -u VIRTUAL_ENV "$runner" "$ENV_NAME" bash "$PWD/release.sh" "$@"
fi
command -v python >/dev/null || { echo "Activate a Python environment" >&2; exit 1; }
exec python . release "$@"
