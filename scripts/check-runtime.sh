#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
[[ "$(node -p 'process.versions.node')" == "$(cat .node-version)" ]]
[[ "npm@$(npm -v)" == "$(node -p "require('./apps/web/package.json').packageManager")" ]]
[[ "$(uv --version | awk '{print $2}')" == 0.13.9 ]]
(cd apps/api && [[ "$(uv run --locked --no-sync python -V)" == "Python $(cat .python-version)" ]])
