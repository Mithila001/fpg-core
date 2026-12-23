#!/usr/bin/env bash
set -euo pipefail

repository_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$repository_root"

if ! command -v python3 >/dev/null 2>&1; then
    echo "Python 3.11 or newer is required. Install the documented prerequisites first." >&2
    exit 1
fi

python3 -c "import sys; assert sys.version_info >= (3, 11), 'Python 3.11+ is required'; print(sys.version)"

if [[ ! -x .venv/bin/python ]]; then
    python3 -m venv .venv
fi

resolved_core_path="$(cd "$repository_root/.." && pwd)"
if [[ ! -f "$resolved_core_path/pyproject.toml" ]]; then
    echo "fpg-core pyproject.toml was not found at $resolved_core_path" >&2
    exit 1
fi

.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -e "$resolved_core_path" -e ".[ui,trials,dev]"

.venv/bin/python -m scripts.verify_fpg_core

echo
echo "FPG Lab initialization completed."
echo "Start the Lab with:"
echo ".venv/bin/python -m fpg_lab"
