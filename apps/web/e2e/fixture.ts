import { execFileSync } from 'node:child_process';
import { randomBytes } from 'node:crypto';
import { fileURLToPath } from 'node:url';
import { test as base } from '@playwright/test';

const apiDir = fileURLToPath(new URL('../../api/', import.meta.url));

export const test = base.extend<{ users: { password: string; other: string } }>(
  {
    users: async ({ baseURL }, use) => {
      if (!baseURL || !process.env.TEST_PRIVATE_OUTPUT)
        throw new Error('Use isolated E2E');
      const users = {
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
              TEST_AUTH_PASSWORD: seed ? users.password : '',
              TEST_AUTH_OTHER_PASSWORD: seed ? users.other : '',
            },
            stdio: 'ignore',
            timeout: 15_000,
          },
        );
      reset(true);
      try {
        await use(users);
      } finally {
        reset(false);
      }
    },
  },
);
