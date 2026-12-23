import { expect, test } from '@playwright/test';
import type { Page } from '@playwright/test';

async function signIn(page: Page, password: string) {
  await page.goto('/');
  await page.getByLabel('メールアドレス').fill('browser@example.com');
  await page.getByLabel('パスワード', { exact: true }).fill(password);
  await page.getByRole('button', { name: 'ログイン', exact: true }).click();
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
}) => {
  const password = process.env.TEST_AUTH_PASSWORD;
  if (!password || !baseURL) throw new Error('Run the isolated E2E script');
  const changed = password + '-changed';
  const other = await browser.newContext({ baseURL });
  try {
    await signIn(page, password);
    await page.reload();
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
