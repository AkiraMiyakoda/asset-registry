import { execFileSync } from 'node:child_process';
import { randomBytes } from 'node:crypto';
import { fileURLToPath } from 'node:url';
import {
  test as base,
  type APIResponse,
  type Response,
  type Page,
} from '@playwright/test';

type LoanLedger = Record<
  string,
  {
    asset: string;
    borrower: string;
    actor: string;
    returned: string | null;
    checkout_request: string;
    return_request: string | null;
  }
>;

const apiDir = fileURLToPath(new URL('../../api/', import.meta.url));

type Operation = {
  action: string;
  actor: string;
  asset?: string;
  outcome: 'unknown' | 'confirmed' | 'rejected';
  request?: string;
  details: Record<string, unknown>;
};

export type Users = {
  loans: LoanLedger;
  password: string;
  other: string;
  assets: Record<string, string>;
  begin: (
    action: string,
    details: Record<string, unknown>,
    asset?: string,
    actor?: string,
  ) => (result: APIResponse | Response) => Promise<void>;
  transition: (
    page: Page,
    asset: string,
    op: keyof typeof transitions,
    borrower?: string,
  ) => Promise<void>;
};
const transitions = {
  checkout: ['asset.checked_out', 'ON_LOAN'],
  return: ['asset.returned', 'AVAILABLE'],
  'start-maintenance': ['asset.maintenance_started', 'MAINTENANCE'],
  'end-maintenance': ['asset.maintenance_ended', 'AVAILABLE'],
  retire: ['asset.retired', 'RETIRED'],
} as const;

export const test = base.extend<{ users: Users }>({
  users: async ({ baseURL }, use) => {
    if (!baseURL || !process.env.TEST_PRIVATE_OUTPUT)
      throw new Error('Use isolated E2E');
    let owner = '';
    const operations: Operation[] = [];
    const users: Users = {
      begin(action, details, asset, actor = admin) {
        // Register before sending. A lost response must leave unknown evidence.
        const entry: Operation = {
          action,
          details,
          asset,
          actor,
          outcome: 'unknown',
        };
        operations.push(entry);
        return async (result) => {
          if (result.status() >= 400 && result.status() < 500) {
            entry.outcome = 'rejected';
            return;
          }
          const request = result.headers()['x-request-id'];
          if (
            !request ||
            result.status() !== (action === 'asset.created' ? 201 : 200)
          )
            throw new Error('Unconfirmed operation');
          const row = await result.json();
          if (
            !row.id ||
            (asset && asset !== row.id) ||
            row.version !== (details.new_version ?? details.version) ||
            row.status !== (details.new_status ?? details.status ?? row.status)
          )
            throw new Error('Unexpected asset response');
          if (action === 'asset.created') users.assets[row.id] = row.asset_code;
          Object.assign(entry, {
            asset: row.id,
            request,
            outcome: 'confirmed',
          });
        };
      },
      async transition(page, asset, op, borrower) {
        const path = '/api/v1/assets/' + asset;
        const { user } = await (
          await page.request.get('/api/v1/auth/me')
        ).json();
        const { csrf_token } = await (
          await page.request.get('/api/v1/auth/csrf')
        ).json();
        const { status, version } = await (await page.request.get(path)).json();
        const [action, target] = transitions[op];
        const details: Record<string, unknown> = {
          previous_status: status,
          new_status: target,
          previous_version: version,
          new_version: version + 1,
        };
        const finish = users.begin(action, details, asset, user.id);
        const result = await page.request.post(path + '/' + op, {
          headers: {
            Origin: new URL(page.url()).origin,
            'X-CSRF-Token': csrf_token,
          },
          data: { version, borrower_id: borrower },
        });
        const request = result.headers()['x-request-id'];
        if (result.ok() && request) {
          if (op === 'checkout') {
            const { items } = await (
              await page.request.get('/api/v1/loans?page_size=100')
            ).json();
            const active = items.filter(
              (row: { asset: { id: string }; returned_at: string | null }) =>
                row.asset.id === asset && row.returned_at === null,
            );
            if (active.length !== 1 || users.loans[active[0].id])
              throw new Error('Ambiguous loan');
            details.loan_id = active[0].id;
            users.loans[active[0].id] = {
              asset,
              borrower: borrower ?? user.id,
              actor: user.id,
              returned: null,
              checkout_request: request,
              return_request: null,
            };
          } else if (op === 'return') {
            const active = Object.entries(users.loans).filter(
              ([, l]) => l.asset === asset && !l.returned,
            );
            if (active.length !== 1 || !active[0])
              throw new Error('Missing checkout');
            const [key, loan] = active[0];
            details.loan_id = key;
            loan.returned = user.id;
            loan.return_request = request;
          }
        }
        await finish(result);
        if (!result.ok()) throw new Error('State operation rejected');
      },
      loans: {} as LoanLedger,
      assets: {} as Record<string, string>,
      password: randomBytes(24).toString('base64url'),
      other: randomBytes(24).toString('base64url'),
    };
    const reset = (seed: boolean) =>
      execFileSync(
        'uv',
        ['run', '--locked', 'python', '-m', 'tests.seed_e2e'],
        {
          cwd: apiDir,
          env: {
            ...process.env,
            TEST_E2E_OPERATIONS: JSON.stringify(operations),
            TEST_E2E_LOANS: JSON.stringify(users.loans),
            TEST_E2E_OWNER: owner,
            TEST_E2E_ASSETS: JSON.stringify(users.assets),
            TEST_AUTH_PASSWORD: seed ? users.password : '',
            TEST_AUTH_OTHER_PASSWORD: seed ? users.other : '',
          },
          stdio: ['ignore', 'pipe', 'ignore'],
          encoding: 'utf8',
          timeout: 15_000,
        },
      );
    owner = reset(true).trim();
    const admin: string = JSON.parse(owner)[0];
    try {
      await use(users);
    } finally {
      reset(false);
    }
  },
});
