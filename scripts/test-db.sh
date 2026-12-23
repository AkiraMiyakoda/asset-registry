#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
root=$PWD
mode="${1:?usage: test-db.sh integration|fault|e2e|coverage}"
case "$mode" in integration|fault|e2e|coverage) ;; *) exit 2 ;; esac

scratch=$(mktemp -d)
export TEST_COMPOSE_PROJECT="asset-m104-$(printf %s "${scratch##*.}" | tr "[:upper:]" "[:lower:]")"
export POSTGRES_DB=asset_registry_test
export MIGRATION_STATEMENT_TIMEOUT_MS=300000 MIGRATION_LOCK_TIMEOUT_MS=5000
for field in ADMIN APP MIGRATION; do
  name="POSTGRES_${field}_PASSWORD"
  export "$name=$(python3 -c 'import secrets; print(secrets.token_hex(24))')"
  if [[ "${GITHUB_ACTIONS:-}" == true ]]; then printf '::add-mask::%s\n' "${!name}"; fi
done

compose_files=(-f "$root/compose.yaml" -f "$root/tests/compose.test.yaml")
if [[ "$mode" == e2e ]]; then
  export TEST_AUTH_KEY_DIR="$scratch"
  for key in limit csrf audit; do
    python3 -c 'import secrets, sys; sys.stdout.buffer.write(secrets.token_bytes(32))' > "$scratch/$key"
    chmod 0444 "$scratch/$key"
  done
  compose_files+=(-f "$root/tests/compose.auth-test.yaml")
fi

compose() {
  docker compose --env-file /dev/null -p "$TEST_COMPOSE_PROJECT" "${compose_files[@]}" "$@"
}
test_pid=
cleanup() {
  local status=$?
  trap - EXIT
  if [[ -n "$test_pid" ]]; then
    kill -TERM -- "-$test_pid" 2>/dev/null || true
    wait "$test_pid" 2>/dev/null || true
  fi
  compose unpause db >/dev/null 2>&1 || true
  if ! compose down --volumes --rmi local --timeout 10; then
    status=1
  fi
  local report="$root/test-results/$mode.xml"
  if [[ -f "$report" && "$mode" != e2e ]]; then
    python3 - "$report" <<'PYTHON' || status=1
import os
import sys
from pathlib import Path

report = Path(sys.argv[1])
content = report.read_text(encoding="utf-8")
for role in ("ADMIN", "APP", "MIGRATION"):
    content = content.replace(os.environ[f"POSTGRES_{role}_PASSWORD"], "[redacted]")
report.write_text(content, encoding="utf-8")
PYTHON
  fi
  if [[ "$mode" == e2e && -f "$root/apps/web/test-results/e2e.xml" ]]; then
    if grep -Fq -- "${TEST_AUTH_PASSWORD:-nonexistent-auth-fixture}" "$root/apps/web/test-results/e2e.xml"; then
      rm -f "$root/apps/web/test-results/e2e.xml"
      printf '%s\n' 'Credential found in E2E artifact; artifact removed.' >&2
      status=1
    fi
  fi
  rm -f "$scratch"/{app,migration,limit,csrf,audit}
  rmdir "$scratch"
  exit "$status"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
umask 077
printf '%s' "$POSTGRES_APP_PASSWORD" > "$scratch/app"
printf '%s' "$POSTGRES_MIGRATION_PASSWORD" > "$scratch/migration"

services=(api)
if [[ "$mode" == e2e ]]; then
  compose up --build --no-deps -d web
  export TEST_WEB_URL="http://$(compose port web 5173)"
  export TEST_AUTH_ORIGIN="$TEST_WEB_URL"
fi
if [[ "$mode" == fault ]]; then services=(migrate); fi
docker compose version
compose config --quiet
compose up --build --wait --wait-timeout 120 "${services[@]}"
export TEST_DB_PORT=$(compose port db 5432 | awk -F: '{print $NF}')
if [[ "$mode" != fault ]]; then
  export TEST_API_URL="http://$(compose port api 8000)"
fi
export TEST_DB_APP_FILE="$scratch/app" TEST_DB_MIGRATION_FILE="$scratch/migration"
if [[ "$mode" == e2e ]]; then
  export TEST_AUTH_PASSWORD="$(python3 -c 'import secrets; print(secrets.token_urlsafe(24))')"
  if [[ "${GITHUB_ACTIONS:-}" == true ]]; then printf '::add-mask::%s\n' "$TEST_AUTH_PASSWORD"; fi
  (cd apps/api && uv run --locked python -m tests.seed_e2e)
  setsid npm --prefix apps/web run test:e2e -- "${@:2}" &
elif [[ "$mode" == coverage ]]; then
  cd apps/api
  setsid uv run --locked pytest tests/unit tests/integration --cov=app --cov-report=term-missing --cov-report=xml:../../test-results/api-coverage.xml --junitxml=../../test-results/coverage.xml -q --tb=short &
else
  cd apps/api
  setsid uv run --locked pytest "tests/$mode" -q -rA --tb=short --junitxml="../../test-results/$mode.xml" &
fi
test_pid=$!
status=0
wait "$test_pid" || status=$?
test_pid=
exit "$status"
