#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
status=0
npm --prefix apps/web audit --audit-level=low || status=1
if ! (
  cd apps/api
  scratch=$(mktemp -d)
  report="$scratch/report.json"
  trap 'rm -rf -- "$scratch"' EXIT
  audit_status=0
  uv run --locked pip-audit --local --cache-dir="$scratch/cache" --format=json --output="$report" || audit_status=$?
  [[ -s "$report" ]] || exit 1
  uv run --locked python - "$report" <<'PY' || exit 1
import json
import sys

with open(sys.argv[1], encoding="utf-8") as report:
    dependencies = json.load(report)["dependencies"]
skipped = [(item["name"], item["skip_reason"]) for item in dependencies if "skip_reason" in item]
vulnerable = [(item["name"], item["version"], vuln["id"]) for item in dependencies
              for vuln in item.get("vulns", [])]
for name, reason in skipped:
    print(f"Skipped {name}: {reason}")
for name, version, identifier in vulnerable:
    print(f"Vulnerable {name}=={version}: {identifier}")
print(f"Python dependency records: {len(dependencies)}, skipped: {len(skipped)}")
sys.exit(bool(skipped or vulnerable))
PY
  exit "$audit_status"
); then status=1; fi
exit "$status"
