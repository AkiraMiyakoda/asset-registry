import { execFileSync } from 'node:child_process';
import { randomBytes } from 'node:crypto';
import { fileURLToPath } from 'node:url';
import { test as base } from '@playwright/test';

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

export const test = base.extend<{
  users: {
    loans: LoanLedger;
    password: string;
    other: string;
    assets: Record<string, string>;
  };
}>({
  users: async ({ baseURL }, use) => {
    if (!baseURL || !process.env.TEST_PRIVATE_OUTPUT)
      throw new Error('Use isolated E2E');
    let owner = '';
    const users = {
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
    try {
      await use(users);
    } finally {
      reset(false);
    }
  },
});
