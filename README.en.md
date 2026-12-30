# Asset Registry

[日本語 (canonical)](README.md) · [Run locally](#setup-and-development) · [Review findings](docs/reviews/m2-02-summary.md)

Asset Registry is a web application and REST API for managing equipment at a fictional small business. The project documents how AI-driven development is applied from requirements analysis through design, implementation, testing and independent review.

A human maintainer approves the requirements and design, decides which risks to accept and authorizes completion and merging. Codex compares design options, implements and tests approved changes, and records the results. A separate Codex session independently reviews the changes.

## Progress and quality metrics

**On December 30, 2026, the maintainer [approved M3-04 and M3-1](docs/m3-04-verification.md#人間による最終承認)** after [two independent reviews](docs/reviews/m3-04-summary.md). [PR #32](https://github.com/AkiraMiyakoda/asset-registry/pull/32) adds screens for checkout, return, starting and ending maintenance, retirement and role-based loan history.

Authentication, asset management, search and the dashboard are available through the Web UI and API as of [M2](docs/reviews/m2-04-summary.md). The results include the [M3-02 loan APIs](docs/reviews/m3-02-summary.md) and M3-03 screens.

| Metric at [M3-05 design approval](docs/m3-05-design.md#人間による最終承認) | Result |
| --- | ---: |
| [Accepted architecture decision records (ADRs)](docs/adr/README.md) | 23 |
| API unit / PostgreSQL integration / combined | 205 / 182 / 387 |
| Web unit / Chromium E2E tests | 121 / 35 |
| **Distinct tests passed** | **543** |
| API line coverage | 95.10% (1,224/1,287 lines) |
| Web line coverage | 92.91% (603/649 lines) |
| [Required CI checks on the approved commit](https://github.com/AkiraMiyakoda/asset-registry/actions/runs/52764950535) | 7/7 passed |
| Failures / errors / skips | 0 / 0 / 0 |

## AI-driven development process

[Specification v0.1.0](docs/specification.md) translates equipment management workflows into functional requirements covering who can do what, nonfunctional requirements such as performance and security, and acceptance criteria.

```mermaid
flowchart TD
    A["Human and AI analyze requirements, AI compares options"] --> B["Human approves specification, ADRs and acceptance criteria"]
    B --> C["Implementation agent writes code and runs tests"]
    C --> D["Separate AI session reviews the spec, diff and independent results"]
    D --> E{"Human evaluates findings and risks"}
    E -->|Changes required| F["Implementation agent reproduces, fixes and retests"]
    F --> D
    E -->|Residual risks accepted| G["Human approves completion and merge"]
    G --> H["Merge after required CI checks pass on the final commit"]
```

## Responsibilities of the maintainer and AI agents

- **The maintainer** sets priorities and acceptance criteria, evaluates review findings and decides whether further changes are required.
- **Codex in the implementation session** compares technical options, writes code and automated tests, and documents verification results and limitations.
- **Codex in a separate review session** checks a specific commit against the specification and compares independent measurements with the implementation report.

## Technical decisions and case studies

### Asset editing and concurrency testing

For FR-006, the [design](docs/m2-01-design.md) requires the API to reject edits based on a stale version. [Issue #17](https://github.com/AkiraMiyakoda/asset-registry/issues/17) records the acceptance criteria. [PR #18](https://github.com/AkiraMiyakoda/asset-registry/pull/18) documents implementation, testing, corrections and final approval.

The [original test](docs/m2-02-verification.md#初回実装時の記録と再確認) passed [CI](https://github.com/AkiraMiyakoda/asset-registry/actions/runs/52169041974). An [independent review](docs/reviews/m2-02-summary.md) found that a wait on an unrelated PostgreSQL connection could satisfy the test. The revised test captures both backend process IDs for each operation and verifies that the first connection blocks the second before releasing the first.

### Design and review decisions

- During the [asset design review](docs/reviews/m2-01-summary.md), the maintainer requested both required fixes and both optional improvements. After the second review, the maintainer [adopted ADRs 0015 and 0016](docs/m2-01-design.md#人間による最終承認).
- For M2-02, the implementation session [addressed and retested all four findings](docs/m2-02-review-01-response.md). The second independent review confirmed all four fixes. The maintainer [decided that no further changes or third review were needed](docs/m2-02-verification.md#人間による最終承認).
- The [second M2-03 review](docs/reviews/m2-03-summary.md) confirmed all four fixes. The maintainer [approved completion](docs/m2-03-verification.md#人間による最終承認) without further changes or a third review.
- The [database readiness analysis](docs/adr/0011-readiness-probe.md) records the alternatives considered and the reasons for rejecting them.

### Preliminary SQL measurements with 10,000 assets

At the expected scale of 10,000 assets, we inspected query plans with `EXPLAIN ANALYZE` and [recorded the median, p95 and maximum](docs/m2-04-performance.md) for seven queries. Dashboard SQL took 0.703 ms at p95. An independent reviewer repeated the measurements in a separate session. The results support adding no new indexes or dedicated summary table at this stage. Production-like API performance testing remains scheduled for M5.

### Design choices and verification results

| Problem | Design | Observed result and evidence |
| --- | --- | --- |
| A stalled database can leave a readiness check running | [Isolate DB access in a child process](docs/adr/0011-readiness-probe.md). Up to 16 requests per worker share one active probe | [Fault tests](docs/development-log-2026-12-23.md) returned 200 for all 12 concurrent checks on a healthy DB. When an established connection stalled, all 12 returned 503 within 4.136 seconds. Checks returned 200 after recovery |
| A read could use stale permissions after a demotion | [Reauthenticate after taking a shared lock](docs/adr/0014-authorization.md). Keep response data selection and the final session check in one transaction | [Isolated route tests](docs/m1-06-review-response.md) returned 401 if demotion committed first. If the read acquired the lock first, demotion waited and the next request returned 401 |
| Duplicate asset codes and lost edits | [Enforce uniqueness after normalization, lock rows and compare versions](docs/adr/0015-asset-model.md) | [Observed database waits](docs/reviews/m2-02-summary.md). Creates returned 201 and 409, edits 200 and 409. One asset remained at version 2 |
| An asset change could survive a failed audit write | [Commit the change and audit entry together](docs/adr/0016-asset-api-audit.md) | [Tests that triggered a DB error during auditing](apps/api/tests/integration/test_assets.py) returned 503 for both create and edit. Assets and audit records stayed unchanged |
| Test cleanup could delete some data before checking ownership | Lock [six tables](docs/m3-02-verification.md) in a dedicated test DB, verify ownership and clean up in one transaction | [M2 cleanup tests](docs/m2-02-review-01-response.md) observed zero deletes on ownership mismatch. All five tables matched their pre-cleanup contents after a late exception. In the [M3-02 independent review](docs/reviews/m3-02-summary.md), tests separated UUIDs by purpose and matched operations and audit entries in both directions. On PostgreSQL, normal and optimized Python runs each passed 68 checks. All 44 additional ownership failures issued no data-changing SQL statements and left all six tables intact |
| API and web types can drift apart | [Use OpenAPI as the contract](docs/adr/0006-api-contract.md) and [compare](scripts/check-contract.sh) FastAPI output and regenerated TypeScript types with the checked-in files | The [API contract check after the M2-02 merge](https://github.com/AkiraMiyakoda/asset-registry/actions/runs/52173897691) found no differences in either file |
| The server commits but the browser misses the success response | [Distinguish an unknown outcome from a confirmed failure](docs/m3-03-verification.md#応答消失の保証範囲). Never retry automatically. Fetch fresh details and history for each verification generation. | [Independent tests](docs/reviews/m3-03-summary.md#第2回) blocked browser delivery after upstream HTTP 200 for checkout and return. Each had one POST and one success audit, with zero retries. History showed the return and no stale responses. This excludes upstream response loss, general network failures and persistent recovery. |
| Checking six transitions across layers | [Independent checks](docs/reviews/m3-04-summary.md) targeted one of five assets in each scenario. The two scenarios covered six transition types, seven actions, nine checkpoints and 90 list comparisons across both roles. | State, version, history, audits and dashboard counts agreed. The other four assets and their related loans and audits stayed unchanged. All 17 waits matched physical connection PIDs to actual blockers. |
| Tests assumed unique, increasing timestamps | Review after 525 passing tests led to matching ledger entries by request ID and version without changing product code or design | Five synthetic time patterns included ties and reversals. Four time and UUID orderings preserved privacy. Incorrect audits, history and timestamps remained detectable. Real clock rollback was untested. |
| Diagnosing failures while keeping public JUnit anonymous | Optional administrator-only records use an allowlist, restricted permissions (0700/0600), exclusive creation and symlink rejection | The initial case-19 failure was narrowed to login input. The root cause remains unknown. |

## Architecture and stack

The system is a [modular monolith](docs/architecture.md) for a single organization. The web app and API build separately. Docker Compose runs the local stack.

- **Web** — React, TypeScript and Vite. Vite proxies same-origin API requests in development.
- **API** — Python, FastAPI and SQLAlchemy Core. The API enforces roles and permissions.
- **Database** — PostgreSQL 18 and Alembic. Separate migration and runtime roles [limit the columns the API can update](docs/database-development.md).

## Features and roadmap

The [development plan](docs/development-plan.md) records approval of completion for [M1](docs/m1-08-verification.md#人間による最終承認), [M2](docs/m2-04-verification.md#人間による最終承認) and [M3-1](docs/m3-04-verification.md#人間による最終承認). M3 as a whole remains incomplete.

- **Authentication UI and API** — The Japanese UI shows API connectivity and lets users sign in, check their email address and session expiry, change their password and sign out. An interactive CLI creates the initial administrator. The API audits authentication events.
- **Asset management API** — Authenticated ADMIN and MEMBER users can [list, search and view assets and retrieve counts by status](docs/openapi.json). Only ADMIN users can register assets and correct basic information. Writes require a same-origin request and a CSRF token. Send the retrieved `version` when editing and fetch the asset again on conflict.
- **Asset UI** — The dashboard opens after sign-in. Select the total to open the [asset list](docs/images/m2-03-assets.png) or a status count to see a filtered list. Select a code or name to see [details](docs/images/m2-03-detail.png). ADMIN users can register and edit assets. On conflict, retrieve and compare the latest values before editing again. Account details and password changes are under アカウント (Account).
- **Loan and status APIs (M3-02)** — The API supports checkout, return, starting and ending maintenance, retirement, loan history and administrator-only borrower selection.
- **Loan and status screens (M3-03)** — Asset details show actions by role and status. Administrators compare the full UUID with the ID the borrower sees under Account and cancel if they cannot verify it. Loan history shows all borrowers to administrators and only personal loans to members. The UI refreshes data on conflict and never automatically retries an operation with an unknown outcome.
- **Planned work** — On December 30, 2026, the maintainer approved the [M3-05 user management design](docs/m3-05-design.md#人間による最終承認) after [two reviews](docs/reviews/m3-05-summary.md). The API (M3-06) and screens (M3-07) remain unimplemented. M3-2 is incomplete. M4 adds audit browsing and CSV import and export. M5 covers production-like performance and backup restoration tests. A public demo is also planned.

<details>
<summary>Asset screens with fictional test data</summary>

The screenshots use separate test fixtures, so asset counts differ.

![Dashboard](docs/images/m2-04-dashboard.png)

![Asset list and filters](docs/images/m2-03-assets.png)

![Asset details](docs/images/m2-03-detail.png)

![Checkout confirmation with fictional UUID](docs/images/m3-03-confirm.png)

![Administrator loan history](docs/images/m3-03-loans.png)

</details>

## Testing strategy and quality gates

The [test strategy](docs/test-strategy.md) uses pytest and Vitest for input boundaries, PostgreSQL for constraints, concurrency and rollback, and Playwright with Chromium for [authentication flows](docs/m1-07-verification.md) and [asset screens](docs/m2-03-verification.md). The 543 tests include 182 PostgreSQL tests within the 387 API tests. This adds 166 over M2 and 22 over M3-03. Reruns, optimized runs, independent checks and performance measurements are excluded.

The seven required checks are Web quality, API quality, PostgreSQL integration, Chromium E2E, API contract, Dependency audit and Secret scan. Minimum line coverage is 80% for the API and 70% for the web app. Counts and coverage alone cannot establish whether a race occurred or whether a test expected the right outcome.

## Verification limits and residual risks

The maintainer kept the quality gates in place and weighed the benefit of more testing against completing the portfolio. The accepted limits include the following.

- **[M106-05](docs/reviews/m1-06-summary.md) ([maintainer decision](docs/m1-06-verification.md#人間による最終承認))** — Resolved through code review and standard regression tests. AI tool safety restrictions prevented five additional fault-injection tests. Whether the session expiry test detects errors under those conditions remains unknown.
- **[M107-01](docs/reviews/m1-07-summary.md)** — The recorded session lifetime was 12 hours and profile reads did not extend it. Tests did not wait 12 hours or independently establish that session creation fell between database timestamps taken before and after login. The latter finding is Low, Accepted, with the improvement still outstanding.
- **[Environment and operations](docs/m1-08-verification.md)** — Verification used an isolated clone on an existing Linux host and GitHub Actions. A fresh OS, shared libraries on minimal Linux, production-like HTTPS, multiple workers, sustained load, Safari and physical iOS devices remain unverified.
- **[Asset API boundaries](docs/m2-02-verification.md#境界と引継ぎ)** — Time can pass between the final session check and commit. A single SQL statement returns the count and items, but separate pages can reflect intervening changes.
- **[Asset UI verification](docs/m2-03-verification.md#受容した制約と引継ぎ)** — BFCache events, HTTP 503 and network failures were simulated. Actual BFCache restoration, assistive technology and a full accessibility audit remain unverified.
- **[Dashboard](docs/m2-04-verification.md)** — Counts and list results can differ if data changes between requests. M3-02 checks API counts after state changes. M3-03 compares dashboard counts with filtered lists after UI actions. [M3-04 verification](docs/m3-04-verification.md) cross-checks all six transitions across the UI, API and database for both roles.

## Setup and development

The default Compose stack lets you check API connectivity. Continue through “Try authentication” to use the asset UI and API.

### Run with Docker Compose

Install Docker Engine and Compose. The setup guide uses `python3` to create the initial configuration and `openssl` to generate authentication keys.

The local stack consists of Vite, FastAPI, PostgreSQL 18, and a one-time Alembic migration job. Generate three local passwords in an ignored `.env` using the [database setup guide](docs/database-development.md), then run:

```sh
docker compose config --quiet
docker compose up -d --build --wait
docker compose ps --all
```

The web app binds to loopback on port 5173 by default. Set `WEB_PORT` in `.env` if that port is in use. The PostgreSQL volume persists after stopping the stack. The guide covers DB roles, readiness, migrations, and recovery.

While the stack is running, check API connectivity in the [web app](http://127.0.0.1:5173). If you change the port, update the URL and `AUTH_ORIGIN` accordingly. Stop with `docker compose stop` and restart the same configuration with `docker compose up -d --no-build --wait`.

#### Try authentication

The default Compose stack runs database migrations with authentication disabled. Once the API is reachable, the Japanese authentication panel reports that authentication is unavailable.

Follow [Enable authentication](docs/database-development.md#認証を有効にする) to configure three separate keys and the allowed web origin, start the stack with `compose.auth.yaml`, verify that the `0004_loans` migration has been applied, and create the initial administrator via the CLI. Use a browser with Web Locks support over HTTPS or a trusted loopback address such as `http://127.0.0.1:5173`.

<details>
<summary>Develop on the host (pinned runtimes, startup, build and contract checks)</summary>

Keep `--no-access-log` when running on the host to prevent search terms from appearing in access logs.

### Local development without containers

These commands run the web app and API independently for frontend work. Without database settings, `/healthz` stays available and `/readyz` reports unavailable.

Use Node.js **24.24.0**, npm **11.21.3**, CPython **3.14.11**, and uv **0.13.9**. The repository pins Node.js in `.node-version` and Python in `apps/api/.python-version`.

Before running `npm ci`, select Node.js 24.24.0 in your version manager or prepend the extracted release's `bin` directory to PATH. Replace the path below with the actual location.

```sh
export PATH="/path/to/node-v24.24.0/bin:$PATH"
node --version  # v24.24.0
npm --version   # 11.21.3
```

If npm reports `EBADENGINE`, compare its `Actual` versions with the values above. Select the same versions in each terminal used to run web commands.

#### Install Python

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

#### Type checking and build

```sh
npm --prefix apps/web run typecheck
npm --prefix apps/web run build
```

Run `npm --prefix apps/web run check` to run both type checking and the build. The build writes to `apps/web/dist/`. To serve the build outside Vite development, route `/healthz` and paths under `/api/v1` to the API at the same origin.

#### OpenAPI contract

To compare the [canonical contract](docs/openapi.json) with the implementation, run the following from the repository root. The server can be stopped. The generator sorts JSON keys, and `diff` prints nothing when the files agree.

```sh
contract=$(mktemp)
(cd apps/api && uv run --locked python -c 'import json; from app.main import app; print(json.dumps(app.openapi(), indent=2, sort_keys=True))') > "$contract" &&
  diff -u docs/openapi.json "$contract"
```

For an intentional contract change, inspect the diff, then run `cp "$contract" docs/openapi.json` to update the contract and review it with the implementation.

</details>

## Quality checks

<details>
<summary>Show prerequisites and check commands</summary>

Install dependencies with the pinned toolchains and lockfiles in the host development instructions. The [M1-04 quality, automated testing and CI foundation](docs/m1-04-review-response.md#第2回独立レビューと最終承認) is complete. Run the checks below locally or in CI. The API coverage check combines unit and integration tests against isolated PostgreSQL.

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

</details>

## Project documents

- [System specification (Japanese)](docs/specification.md)
- [Development plan (Japanese)](docs/development-plan.md)
- [Contribution guide (Japanese)](CONTRIBUTING.md)
- [AI development policy (Japanese)](docs/ai-development-policy.md)
- [Test strategy (Japanese)](docs/test-strategy.md)
- [Architecture](docs/architecture.md)
- [Architecture decision records](docs/adr/README.md)
- [M1-03 review and verification limits](docs/m1-03-review-response.md#未検証事項の引き継ぎ)
- [Development workflow](docs/development-workflow.md)
- [M2-02 development log](docs/development-log-2026-12-28.md#m2-02-資産管理-api)
- [Both rounds of independent review](docs/reviews/m2-02-summary.md)

## License

The project source is licensed under the [MIT License](LICENSE). [Third-party licenses](docs/third-party-licenses.md) are recorded separately.
