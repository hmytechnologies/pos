#!/usr/bin/env bash
# Regenerate ../openapi.yaml, or with --check fail if the committed file is stale.
set -euo pipefail
cd "$(dirname "$0")/.."
target=../openapi.yaml
if [[ "${1:-}" == "--check" ]]; then
  tmp=$(mktemp)
  trap 'rm -f "$tmp"' EXIT
  uv run python manage.py spectacular --file "$tmp" --validate --fail-on-warn
  diff -u "$target" "$tmp" || { echo "openapi.yaml is stale: run backend/scripts/schema.sh" >&2; exit 1; }
else
  uv run python manage.py spectacular --file "$target" --validate --fail-on-warn
fi
