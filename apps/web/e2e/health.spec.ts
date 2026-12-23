import { execFileSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { expect, test } from '@playwright/test';

const root = fileURLToPath(new URL('../../../', import.meta.url));

test('real same-origin health check and missing AbortSignal APIs', async ({
  page,
}) => {
  await page.addInitScript(() => {
    Object.defineProperty(AbortSignal, 'any', { value: undefined });
    Object.defineProperty(AbortSignal, 'timeout', { value: undefined });
  });
  const response = page.waitForResponse(
    (candidate) =>
      new URL(candidate.url()).pathname === '/healthz' &&
      candidate.status() === 200,
  );
  await page.goto('/');
  expect(new URL((await response).url()).origin).toBe(
    new URL(page.url()).origin,
  );
  await expect(
    page.getByRole('heading', { name: 'Asset Registry' }),
  ).toBeVisible();
  await expect(page.getByRole('status')).toHaveText('API に接続できました');
});

test('shows the failure when the isolated API stops', async ({ page }) => {
  const project = process.env.TEST_COMPOSE_PROJECT;
  if (!project || !/^asset-m104-[a-z0-9]+$/.test(project)) {
    throw new Error('Run E2E with the isolated Compose test script');
  }
  const compose = (...args: string[]) =>
    execFileSync(
      'docker',
      [
        'compose',
        '--env-file',
        '/dev/null',
        '-p',
        project,
        '-f',
        'compose.yaml',
        '-f',
        'tests/compose.test.yaml',
        '-f',
        'tests/compose.auth-test.yaml',
        ...args,
      ],
      { cwd: root, timeout: 25_000 },
    );

  test.setTimeout(70_000);
  try {
    compose('stop', 'api');
    await page.goto('/');
    await expect(page.getByRole('status')).toHaveText(
      'API への通信に失敗しました',
    );
  } finally {
    compose('up', '-d', '--no-deps', '--wait', '--wait-timeout', '20', 'api');
    // Probe through the Web service after Docker resolves the current API address.
    await expect
      .poll(async () => (await page.request.get('/healthz')).status())
      .toBe(200);
  }
});
