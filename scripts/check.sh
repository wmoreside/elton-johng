#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."

run_check() {
    local label=$1
    shift

    printf '\n==> %s (%s)\n' "$label" "$*"

    "$@"
}

run_check "Lint" uv run ruff check --fix
run_check "Format" uv run ruff format
run_check "Type Check" uv run ty check
run_check "Test" uv run pytest -q

printf '\nAll checks passed.\n'
