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

compose_files=(-f "$root/compose.yaml" -f "$root/tests/compose.test.yaml")
if [[ "$mode" != fault ]]; then
  export TEST_AUTH_KEY_DIR="$scratch"
  compose_files+=(-f "$root/tests/compose.auth-test.yaml")
  compose_files+=(-f "$root/tests/compose.identity-test.yaml")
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
    if [[ "$status" -eq 0 ]]; then status=1; fi
  fi
  if ! python3 "$root/scripts/safe-test-report.py" junit "$scratch/report.xml" "$report"; then
    if [[ "$status" -eq 0 ]]; then status=1; fi
  fi
  if [[ "$mode" == coverage ]]; then
    if ! python3 "$root/scripts/safe-test-report.py" coverage "$scratch/coverage.xml" "$root/test-results/api-coverage.xml"; then
      if [[ "$status" -eq 0 ]]; then status=1; fi
    fi
  fi
  if ! rm -rf -- "$scratch"; then
    if [[ "$status" -eq 0 ]]; then status=1; fi
  fi
  exit "$status"
}
report="$root/test-results/$mode.xml"
if [[ "$mode" == e2e ]]; then report="$root/apps/web/test-results/e2e.xml"; fi
rm -f "$report"
if [[ "$mode" == coverage ]]; then rm -f "$root/test-results/api-coverage.xml"; fi
export TEST_PRIVATE_OUTPUT="$scratch"
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
umask 077
for field in ADMIN APP MIGRATION; do
  name="POSTGRES_${field}_PASSWORD"
  export "$name=$(python3 -c 'import secrets; print(secrets.token_hex(24))')"
  if [[ "${GITHUB_ACTIONS:-}" == true ]]; then printf '::add-mask::%s\n' "${!name}"; fi
done

if [[ "$mode" != fault ]]; then
  for key in limit csrf audit; do
    python3 -c 'import secrets, sys; sys.stdout.buffer.write(secrets.token_bytes(32))' > "$scratch/$key"
    chmod 0444 "$scratch/$key"
  done
fi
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
  setsid npm --prefix apps/web run test:e2e -- "${@:2}" > "$scratch/raw.log" 2>&1 &
elif [[ "$mode" == coverage ]]; then
  cd apps/api
  setsid uv run --locked pytest tests/unit tests/integration --cov=app --cov-report=term-missing --cov-report=xml:"$scratch/coverage.xml" --junitxml="$scratch/report.xml" --basetemp="$scratch/pytest" -q --tb=no > "$scratch/raw.log" 2>&1 &
else
  cd apps/api
  setsid uv run --locked pytest "tests/$mode" -q --tb=no --basetemp="$scratch/pytest" --junitxml="$scratch/report.xml" > "$scratch/raw.log" 2>&1 &
fi
test_pid=$!
status=0
wait "$test_pid" || status=$?
test_pid=
if [[ "$status" -ne 0 ]]; then
  printf '%s\n' 'Test process failed; credential-bearing diagnostics were suppressed.' >&2
fi
exit "$status"
