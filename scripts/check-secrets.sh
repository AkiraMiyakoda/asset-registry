#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
scratch=$(mktemp -d)
trap 'rm -rf -- "$scratch"' EXIT
archive="$scratch/gitleaks.tar.gz"
curl -fsSL https://github.com/gitleaks/gitleaks/releases/download/v8.30.1/gitleaks_8.30.1_linux_x64.tar.gz -o "$archive"
printf '%s  %s\n' 551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb "$archive" | sha256sum -c -
tar -xzf "$archive" -C "$scratch" gitleaks
status=0
scanner="$scratch/gitleaks"
"$scanner" git --redact=100 --no-banner --log-opts="--all --diff-merges=separate" . || status=1
if [[ -n "${BASE_SHA:-}" && -n "${HEAD_SHA:-}" ]]; then
  "$scanner" git --redact=100 --no-banner --log-opts="--diff-merges=separate $BASE_SHA..$HEAD_SHA" . || status=1
fi
mkdir "$scratch/tracked"
git archive HEAD | tar -x -C "$scratch/tracked"
"$scanner" dir --redact=100 --no-banner "$scratch/tracked" || status=1
exit "$status"
