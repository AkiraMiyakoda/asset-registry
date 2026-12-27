import { expect } from '@playwright/test';
import { test } from './fixture';
import type { Page } from '@playwright/test';

function deferred() {
  let resolve!: () => void;
  const promise = new Promise<void>((done) => {
    resolve = done;
  });
  return { promise, resolve };
}

async function signIn(
  page: Page,
  password: string,
  email = 'browser@example.com',
) {
  await page.goto('/');
  await page.getByLabel('メールアドレス').fill(email);
  await page.getByLabel('パスワード', { exact: true }).fill(password);
  await page.getByRole('button', { name: 'ログイン', exact: true }).click();
  await expect(
    page.getByRole('heading', { name: 'ダッシュボード' }),
  ).toBeVisible();
  await page.getByRole('link', { name: 'アカウント' }).click();
  await expect(page.getByRole('heading', { name: 'アカウント' })).toBeVisible();
}

async function changePassword(page: Page, current: string, next: string) {
  await page.getByLabel('現在のパスワード').fill(current);
  await page.getByLabel('新しいパスワード', { exact: true }).fill(next);
  await page.getByLabel('新しいパスワードの確認').fill(next);
  await page.getByRole('button', { name: '変更する', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'ログイン' })).toBeVisible();
}

test('reloads a session, invalidates both devices on password change and logs out', async ({
  page,
  browser,
  baseURL,
  users,
}) => {
  const password = users.password;
  if (!password || !baseURL) throw new Error('Run the isolated E2E script');
  const changed = password + '-changed';
  const other = await browser.newContext({ baseURL });
  try {
    await signIn(page, password);
    await page.reload();
    await expect(page.getByText('検証管理者 (ADMIN)')).toBeVisible();
    await expect(
      page.getByRole('heading', { name: 'アカウント' }),
    ).toBeVisible();
    const second = await other.newPage();
    await signIn(second, password);
    await changePassword(page, password, changed);
    await second.reload();
    await expect(
      second.getByRole('heading', { name: 'ログイン' }),
    ).toBeVisible();
    await signIn(page, changed);
    await changePassword(page, changed, password);
    await signIn(page, password);
    await page.getByRole('button', { name: 'ログアウト' }).click();
    await expect(page.getByRole('heading', { name: 'ログイン' })).toBeVisible();
  } finally {
    await other.close();
  }
});

test('a member can change their own password and sign in again', async ({
  page,
  users,
}) => {
  const email = 'other@example.com';
  const member = page.getByText('別の検証利用者 (MEMBER)', { exact: true });
  await signIn(page, users.other, email);
  await expect(member).toBeVisible();
  await page.reload();
  await expect(member).toBeVisible();

  const changed = users.other + '-changed';
  await changePassword(page, users.other, changed);
  await signIn(page, changed, email);
  await expect(member).toBeVisible();
  await page.getByRole('button', { name: 'ログアウト' }).click();
  await expect(page.getByRole('heading', { name: 'ログイン' })).toBeVisible();
});

test('other tab logout clears the old identity and password inputs', async ({
  page,
  context,
  users,
}) => {
  const other = await context.newPage();
  await signIn(page, users.password);
  await other.goto('/#/account');
  await expect(
    other.getByRole('heading', { name: 'アカウント' }),
  ).toBeVisible();
  await page.getByLabel('現在のパスワード').fill(users.password);
  await other.getByRole('button', { name: 'ログアウト' }).click();
  await expect(page.getByRole('heading', { name: 'ログイン' })).toBeVisible();
  await expect(page.getByLabel('パスワード', { exact: true })).toBeEmpty();
});

for (const operation of ['ログアウト', '変更する'] as const) {
  test(`rejects the old ${operation} after a session switch during its preparation`, async ({
    page,
    context,
    users,
    baseURL,
  }) => {
    if (!baseURL) throw new Error('Missing test origin');
    const other = await context.newPage();
    await signIn(page, users.password);
    const probe = deferred();
    const release = deferred();
    await page.route(
      '**/api/v1/auth/me',
      async (route) => {
        probe.resolve();
        await release.promise;
        await route.continue();
      },
      { times: 1 },
    );
    if (operation === '変更する') {
      await page.getByLabel('現在のパスワード').fill(users.password);
      await page
        .getByLabel('新しいパスワード', { exact: true })
        .fill(users.password + '-new');
      await page
        .getByLabel('新しいパスワードの確認')
        .fill(users.password + '-new');
    }
    const click = page
      .getByRole('button', { name: operation, exact: true })
      .click();
    try {
      await probe.promise;
      const csrf = await other.request.get('/api/v1/auth/csrf');
      const credential: { csrf_token: string } = await csrf.json();
      const logout = await other.request.post('/api/v1/auth/logout', {
        data: {},
        headers: { Origin: baseURL, 'X-CSRF-Token': credential.csrf_token },
      });
      expect(logout.status()).toBe(204);
      const login = await other.request.post('/api/v1/auth/login', {
        data: { email: 'other@example.com', password: users.other },
        headers: { Origin: baseURL },
      });
      expect(login.status()).toBe(200);
    } finally {
      release.resolve();
    }
    await click;
    await expect(page.getByRole('alert')).toContainText(
      '認証状態が変更されました',
    );
    await expect(page.getByRole('heading', { name: 'アカウント' })).toHaveCount(
      0,
    );
    await other.goto('/#/account');
    await expect(other.getByText('別の検証利用者 (MEMBER)')).toBeVisible();
  });
}

test('a delayed identity check cannot replace the identity from another tab', async ({
  page,
  context,
  users,
  baseURL,
}) => {
  if (!baseURL) throw new Error('Missing test origin');
  const other = await context.newPage();
  await signIn(page, users.password);
  await other.goto('/#/account');
  await expect(
    other.getByRole('heading', { name: 'アカウント' }),
  ).toBeVisible();

  const captured = deferred();
  const release = deferred();
  const finished = deferred();
  await page.route(
    '**/api/v1/auth/me',
    async (route) => {
      const oldResponse = await route.fetch();
      captured.resolve();
      try {
        await release.promise;
        await route.fulfill({ response: oldResponse });
      } catch {
        // A notified tab aborts the obsolete fetch.
      } finally {
        finished.resolve();
      }
    },
    { times: 1 },
  );
  await page.reload();
  await captured.promise;
  try {
    const token: { csrf_token: string } = await (
      await other.request.get('/api/v1/auth/csrf')
    ).json();
    const logout = await other.request.post('/api/v1/auth/logout', {
      data: {},
      headers: { Origin: baseURL, 'X-CSRF-Token': token.csrf_token },
    });
    expect(logout.status()).toBe(204);
    const login = await other.request.post('/api/v1/auth/login', {
      data: { email: 'other@example.com', password: users.other },
      headers: { Origin: baseURL },
    });
    expect(login.status()).toBe(200);
    await other.evaluate(() => {
      const channel = new BroadcastChannel('asset-registry-auth');
      channel.postMessage('changed');
      channel.close();
    });
    await expect(page.getByText('別の検証利用者 (MEMBER)')).toBeVisible();
  } finally {
    release.resolve();
    await finished.promise;
  }
  await expect(page.getByText('別の検証利用者 (MEMBER)')).toBeVisible();
});

test('a lost logout response clears the alert after manual confirmation', async ({
  page,
  users,
}) => {
  await signIn(page, users.password);
  let requests = 0;
  await page.route('**/api/v1/auth/logout', async (route) => {
    requests += 1;
    const server = await route.fetch();
    expect(server.status()).toBe(204);
    await route.abort();
  });
  await page.getByRole('button', { name: 'ログアウト' }).click();
  await expect(page.getByRole('alert')).toContainText(
    '処理結果を確認できません',
  );
  await page.getByRole('button', { name: '再試行' }).click();
  await expect(page.getByRole('heading', { name: 'ログイン' })).toBeVisible();
  await expect(page.getByRole('alert')).toHaveCount(0);
  expect(requests).toBe(1);
});
