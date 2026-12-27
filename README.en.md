# Asset Registry

[日本語](README.md)

Asset Registry is a portfolio project for building a web app and REST API to track equipment, loans, and returns at a fictional small company. It demonstrates AI-assisted software development from requirements and design through testing, review, release, and operations. A human maintainer owns the final decisions.

On December 28, 2026, the maintainer approved completion of **M1-08 and milestone M1** after the first independent review. Verification combined an isolated fresh clone on an existing Linux host with GitHub Actions. The maintainer accepted the limitation that installation on a fresh OS remains unverified. [Verification and final approval](docs/m1-08-verification.md#人間による最終承認)

The Japanese web UI shows API connectivity. With authentication enabled, users can sign in, view their email address and session expiry, change their own password, and sign out. The API returns the current user's profile and records authentication events in the audit log. An interactive CLI creates the initial administrator.

The [M1-06 authorization layer](docs/m1-06-verification.md#人間による最終承認) checks the caller’s role, identity, and the target resource. M1-07 tested authentication and authorization with PostgreSQL and verified that both ADMIN and MEMBER users could sign in, change their own passwords, and sign in again in Chromium. Loan management and the public demo are planned for later milestones. Production HTTPS termination and Safari on physical iOS devices remain unverified.

[M2-02](docs/m2-02-verification.md#人間による最終承認) added the asset management API. The asset management UI and dashboard are not yet available.

With authentication enabled, ADMIN and MEMBER users can list, search, and view assets through the [asset API](docs/openapi.json). Only ADMIN users can register assets or correct basic information. Writes require a same-origin request and a CSRF token. Send the retrieved version when editing and fetch the asset again on conflict. Keep `--no-access-log` when running on the host to keep search terms out of access logs.

The web app uses TypeScript, React, and Vite. The API uses Python and FastAPI. The approved design uses PostgreSQL for storage and Docker Compose for the full local environment.

## Run with Docker Compose

Install Docker Engine and Compose. The setup guide uses `python3` to create the initial configuration and `openssl` to generate authentication keys.

The local stack consists of Vite, FastAPI, PostgreSQL 18, and a one-time Alembic migration job. Generate three local passwords in an ignored `.env` using the [database setup guide](docs/database-development.md), then run:

```sh
docker compose config --quiet
docker compose up -d --build --wait
docker compose ps --all
```

The web app binds to loopback on port 5173 by default. Set `WEB_PORT` in `.env` if that port is in use. The PostgreSQL volume persists after stopping the stack. The guide covers DB roles, readiness, migrations, and recovery.

While the stack is running, check API connectivity in the [web app](http://127.0.0.1:5173). If you change the port, update the URL and `AUTH_ORIGIN` accordingly. Stop with `docker compose stop` and restart the same configuration with `docker compose up -d --no-build --wait`.

### Try authentication

The default Compose stack runs database migrations with authentication disabled. Once the API is reachable, the Japanese authentication panel reports that authentication is unavailable.

Follow [Enable authentication](docs/database-development.md#認証を有効にする) to configure three separate keys and the allowed web origin, start the stack with `compose.auth.yaml`, verify that the `0003_assets` migration has been applied, and create the initial administrator via the CLI. Use a browser with Web Locks support over HTTPS or a trusted loopback address such as `http://127.0.0.1:5173`.

## Local development without containers

These commands run the web app and API independently for frontend work. Without database settings, `/healthz` stays available and `/readyz` reports unavailable.

Use Node.js **24.24.0**, npm **11.21.3**, CPython **3.14.11**, and uv **0.13.9**. The repository pins Node.js in `.node-version` and Python in `apps/api/.python-version`.

Before running `npm ci`, select Node.js 24.24.0 in your version manager or prepend the extracted release's `bin` directory to PATH. Replace the path below with the actual location.

```sh
export PATH="/path/to/node-v24.24.0/bin:$PATH"
node --version  # v24.24.0
npm --version   # 11.21.3
```

If npm reports `EBADENGINE`, compare its `Actual` versions with the values above. Select the same versions in each terminal used to run web commands.

### Install Python

On Linux x86_64 with glibc, extract `uv-x86_64-unknown-linux-gnu.tar.gz` from [uv 0.13.9](https://github.com/astral-sh/uv/releases/tag/0.13.9) and prepend the directory containing `uv` to PATH.

Check that `uv --version` reports 0.13.9, then try `uv python install 3.14.11`. That release of uv can report `No download found` when its catalog lacks the requested build. On Linux x86_64 with glibc, you can download and extract the [Astral release archive](https://github.com/astral-sh/python-build-standalone/releases/tag/20261215).

```sh
python_dir=$(mktemp -d)
curl -fL https://github.com/astral-sh/python-build-standalone/releases/download/20261215/cpython-3.14.11%2B20261215-x86_64-unknown-linux-gnu-install_only.tar.gz -o "$python_dir/cpython.tar.gz"
printf '%s  %s\n' a4077fcbc4043af06bde0e6739bacc660dcbacb52d39d0f69287031f6113d018 "$python_dir/cpython.tar.gz" | sha256sum -c - &&
  tar -xzf "$python_dir/cpython.tar.gz" -C "$python_dir"
"$python_dir/python/bin/python3.14" --version  # Python 3.14.11
export PATH="$python_dir/python/bin:$PATH"
```

For other operating systems or CPU architectures, use a matching archive from that release or [Python.org's 3.14.11 release](https://www.python.org/downloads/release/python-31411/). Check the executable with `--version` and add it to PATH, or run `uv sync --locked --python /path/to/python3.14` from `apps/api`. After installing dependencies, verify that `(cd apps/api && uv run --locked python --version)` reports `Python 3.14.11`.

Install from the lockfiles from the repository root.

```sh
npm --prefix apps/web ci
(cd apps/api && uv sync --locked)
```

Start the API and web development servers from the repository root in separate terminals.

```sh
(cd apps/api && uv run --locked uvicorn app.main:app --no-access-log --host 127.0.0.1 --port 8000)
```

```sh
npm --prefix apps/web run dev
```

Open [the web app](http://127.0.0.1:5173/). The page displays a loading state followed by a connection result in Japanese. Keep both servers running and check the responses below in another terminal. Vite forwards same-origin requests to `/healthz` and paths under `/api/v1` to the API.

```sh
curl -fsS http://127.0.0.1:8000/healthz
curl -fsS http://127.0.0.1:8000/openapi.json
```

The health check returns `{"status":"ok"}` and the OpenAPI endpoint returns JSON. After checking both responses, stop only the API and reload the web page to verify the connection error.

The API starts with its OpenAPI JSON endpoint enabled. Set `ASSET_REGISTRY_OPENAPI_ENABLED=false` in the API process environment to disable it. [The example file](apps/api/.env.example) documents the setting.

### Type checking and build

```sh
npm --prefix apps/web run typecheck
npm --prefix apps/web run build
```

Run `npm --prefix apps/web run check` to run both type checking and the build. The build writes to `apps/web/dist/`. To serve the build outside Vite development, route `/healthz` and paths under `/api/v1` to the API at the same origin.

### OpenAPI contract

To compare the [canonical contract](docs/openapi.json) with the implementation, run the following from the repository root. The server can be stopped. The generator sorts JSON keys, and `diff` prints nothing when the files agree.

```sh
contract=$(mktemp)
(cd apps/api && uv run --locked python -c 'import json; from app.main import app; print(json.dumps(app.openapi(), indent=2, sort_keys=True))') > "$contract" &&
  diff -u docs/openapi.json "$contract"
```

For an intentional contract change, inspect the diff, then run `cp "$contract" docs/openapi.json` to update the contract and review it with the implementation.

## Project documents

- [System specification (Japanese)](docs/specification.md)
- [Development plan (Japanese)](docs/development-plan.md)
- [Contribution guide (Japanese)](CONTRIBUTING.md)
- [AI development policy (Japanese)](docs/ai-development-policy.md)
- [Test strategy (Japanese)](docs/test-strategy.md)
- [Architecture](docs/architecture.md)
- [Architecture decision records](docs/adr/README.md)
- [M1-03 review and verification limits](docs/m1-03-review-response.md#未検証事項の引き継ぎ)

## License

The project source is licensed under the [MIT License](LICENSE). [Third-party licenses](docs/third-party-licenses.md) are recorded separately.

## Quality checks

Install dependencies with the pinned toolchains and lockfiles above. The [M1-04 quality, automated testing and CI foundation](docs/m1-04-review-response.md#第2回独立レビューと最終承認) is complete. Run the checks below locally or in CI. The API coverage check combines unit and integration tests against isolated PostgreSQL.

Database tests require Docker Compose, Bash, `python3` and `setsid`. Run E2E tests on a Linux host that can launch the Chromium build downloaded below.

```sh
npm --prefix apps/web run check
npm --prefix apps/web run test:coverage
(cd apps/api && uv run --locked ruff check . && uv run --locked ruff format --check .)
(cd apps/api && uv run --locked mypy app migrations scripts tests)
./scripts/test-db.sh coverage
./scripts/check-contract.sh
./scripts/test-db.sh integration
apps/web/node_modules/.bin/playwright install chromium
./scripts/test-db.sh e2e
./scripts/check-dependencies.sh
./scripts/check-secrets.sh
```

The Docker test script creates and cleans up isolated projects. Run `./scripts/test-db.sh fault` for readiness fault tests. See the [test strategy](docs/test-strategy.md), [M1-04 verification record](docs/m1-04-verification.md), and [M1-05 verification record](docs/m1-05-verification.md).

## Additional verification and development priorities for M1-06

The [M1-06 authorization work](https://github.com/AkiraMiyakoda/asset-registry/pull/9) passed the standard regression suite and [all seven required CI checks](https://github.com/AkiraMiyakoda/asset-registry/actions/runs/52148617511). Safety restrictions in the AI development tool prevented us from running five additional fault-injection tests. Whether the session expiry test would detect errors under those five conditions remains unverified.

The maintainer prioritized completing the portfolio as a whole while retaining the existing quality standards and required CI checks. The verification gap accepted at [M1-06 final approval](docs/m1-06-verification.md#人間による最終承認) remains in M1-07.

## Scope of M1-07 verification

The tests confirmed that the recorded expiry time is 12 hours after session creation and that reading the current user’s profile does not extend the expiry. They did not wait 12 hours or check whether the creation time fell between database timestamps taken immediately before and after login. The maintainer accepted the latter gap as [M107-01 (Low)](docs/reviews/m1-07-summary.md). Its status is Accepted. The test improvement remains unimplemented.
