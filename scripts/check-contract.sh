#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
scratch=$(mktemp -d)
trap 'rm -f "$scratch/openapi.json" "$scratch/schema.d.ts"; rmdir "$scratch"' EXIT
(cd apps/api && uv run --locked python -m scripts.export_openapi) > "$scratch/openapi.json"
diff -u docs/openapi.json "$scratch/openapi.json"
apps/web/node_modules/.bin/openapi-typescript docs/openapi.json -o "$scratch/schema.d.ts"
diff -u apps/web/src/api/generated/schema.d.ts "$scratch/schema.d.ts"
