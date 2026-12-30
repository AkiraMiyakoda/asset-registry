import { expect, type Page } from '@playwright/test';
import { test, type Users } from './fixture';

const path = '/api/v1/assets';
const list = '#/assets';
async function login(
  page: Page,
  password: string,
  member = false,
  openList = true,
) {
  await page.goto('/');
  await page
    .getByLabel('メールアドレス')
    .fill(member ? 'other@example.com' : 'browser@example.com');
  await page.getByLabel('パスワード', { exact: true }).fill(password);
  await page.getByRole('button', { name: 'ログイン' }).click();
  await expect(
    page.getByRole('heading', { name: 'ダッシュボード' }),
  ).toBeVisible();
  if (!openList) return;
  await page.getByRole('link', { name: '資産一覧' }).click();
  await expect(page.getByRole('heading', { name: '資産一覧' })).toBeVisible();
}
function observe(page: Page) {
  const requests: URL[] = [];
  page.on('request', (r) => {
    const url = new URL(r.url());
    if (url.pathname === path && r.method() === 'GET') requests.push(url);
  });
  return requests;
}
async function seed(page: Page, users: Users, count: number) {
  const { csrf_token } = await (
    await page.request.get('/api/v1/auth/csrf')
  ).json();
  const names = [
    '開発用ノートPC',
    '会議室プロジェクター',
    '受付タブレット',
    '検証用スマートフォン',
    'デザイン用モニター',
    'USB-C ドック',
  ];
  for (let i = 1; i <= count; i++) {
    const finish = users.begin('asset.created', {
      status: 'AVAILABLE',
      version: 1,
    });
    const r = await page.request.post(path, {
      headers: {
        Origin: new URL(page.url()).origin,
        'X-CSRF-Token': csrf_token,
      },
      data: {
        asset_code: 'EQ-' + String(i).padStart(3, '0'),
        ...(i === 23
          ? {
              model: 'LT-23',
              manufacturer: '架空テクノロジー',
              notes: '会議室 A 共用',
            }
          : {}),
        name: names[i - 1] ?? '業務用端末 ' + i,
        category: i === 2 ? '映像機器' : i === 6 ? '周辺機器' : '端末',
      },
    });
    expect(r.status()).toBe(201);
    await finish(r);
  }
}

test('registration, detail, concurrent edit and explicit re-edit', async ({
  page,
  users,
  context,
}) => {
  await login(page, users.password);
  await page.getByRole('link', { name: '資産登録' }).click();
  await page.getByLabel('管理番号', { exact: true }).fill('pc-010');
  await page.getByLabel('資産名', { exact: true }).fill('開発用ノートPC');
  await page.getByLabel('カテゴリ', { exact: true }).fill('端末');
  await page.getByLabel('備考', { exact: true }).fill('会議室 A\n共用');
  await page.getByLabel('メーカー', { exact: true }).fill('架空製作所');
  const register = users.begin('asset.created', {
    status: 'AVAILABLE',
    version: 1,
  });
  const created = page.waitForResponse(
    (r) =>
      r.request().method() === 'POST' && new URL(r.url()).pathname === path,
  );
  await page.getByRole('button', { name: '保存' }).click();
  const row = await (await created).json();
  await register(await created);
  await expect(page.getByText('PC-010')).toBeVisible();
  const second = await context.newPage();
  await second.goto('/' + list + '/' + row.id + '/edit');
  await expect(second.getByLabel('資産名', { exact: true })).toHaveValue(
    row.name,
  );
  await page.getByRole('link', { name: '編集' }).click();
  await page.getByLabel('カテゴリ', { exact: true }).fill('PC');
  await page.getByLabel('メーカー', { exact: true }).fill('—');
  const edit = users.begin(
    'asset.updated',
    {
      previous_version: 1,
      new_version: 2,
      changed_fields: ['category', 'manufacturer'],
    },
    row.id,
  );
  const edited = page.waitForResponse((r) => r.request().method() === 'PATCH');
  await page.getByRole('button', { name: '保存' }).click();
  await edit(await edited);
  await expect(page.getByText('PC', { exact: true })).toBeVisible();
  await second.getByLabel('資産名', { exact: true }).fill('訂正した端末');
  await second.getByLabel('メーカー', { exact: true }).fill('　');
  const conflict = users.begin(
    'asset.updated',
    {
      previous_version: 1,
      new_version: 2,
      changed_fields: ['manufacturer', 'name'],
    },
    row.id,
  );
  const refused = second.waitForResponse(
    (r) => r.request().method() === 'PATCH',
  );
  await second.getByRole('button', { name: '保存' }).click();
  await conflict(await refused);
  await second.getByRole('button', { name: '最新の内容を取得' }).click();
  await expect(
    second.getByRole('cell', { name: '「PC」', exact: true }),
  ).toBeVisible();
  const maker = second
    .getByRole('row')
    .filter({ has: second.getByRole('rowheader', { name: 'メーカー' }) });
  await expect(maker.getByRole('cell')).toHaveText(['未設定', '「—」']);
  await second.getByRole('button', { name: '最新の版を基に再編集' }).click();
  await expect(second.getByLabel('メーカー', { exact: true })).toHaveValue(
    '　',
  );
  await expect(second.getByLabel('カテゴリ', { exact: true })).toHaveValue(
    'PC',
  );
  const reedit = users.begin(
    'asset.updated',
    {
      previous_version: 2,
      new_version: 3,
      changed_fields: ['manufacturer', 'name'],
    },
    row.id,
  );
  const updated = second.waitForResponse(
    (r) =>
      r.request().method() === 'PATCH' &&
      new URL(r.url()).pathname === path + '/' + row.id,
  );
  await second.getByRole('button', { name: '保存' }).click();
  const saved = await updated;
  await reedit(saved);
  expect(saved.request().postDataJSON().manufacturer).toBeNull();
  expect((await saved.json()).manufacturer).toBeNull();
  await expect(
    second.getByRole('heading', { name: '訂正した端末' }),
  ).toBeVisible();
});

test('filters, pagination, history, restoration, keyboard and narrow layout', async ({
  page,
  users,
}) => {
  await login(page, users.password);
  await seed(page, users, 23);
  await page.setViewportSize({ width: 1280, height: 856 });
  const urls = observe(page);
  await page.reload();
  await expect(page.locator('tbody tr')).toHaveCount(20);
  if (process.env.TEST_CAPTURE_DIR)
    await page.screenshot({
      path: process.env.TEST_CAPTURE_DIR + '/assets.png',
    });
  const search = page.getByRole('searchbox');
  await search.fill('EQ-');
  await page.getByLabel('カテゴリ').fill('端末');
  await page.getByRole('combobox', { name: '状態' }).selectOption('AVAILABLE');
  await search.press('Enter');
  await expect(page.getByText('EQ-021')).toBeVisible();
  await page.getByRole('button', { name: '次へ' }).click();
  await expect(page.getByText('EQ-023')).toBeVisible();
  const check = async () => {
    await expect(page.getByText('EQ-023')).toBeVisible();
    await expect(search).toHaveValue('EQ-');
    expect(Object.fromEntries(urls.at(-1)!.searchParams)).toMatchObject({
      q: 'EQ-',
      category: '端末',
      status: 'AVAILABLE',
      page: '2',
    });
  };
  await page.reload();
  await check();
  await page.getByRole('link', { name: 'EQ-023' }).press('Enter');
  await expect(page.getByRole('heading', { name: '資産詳細' })).toBeFocused();
  await page.goBack();
  await check();
  await page.goForward();
  await expect(page.getByRole('link', { name: '編集' })).toBeVisible();
  if (process.env.TEST_CAPTURE_DIR)
    await page.screenshot({
      fullPage: true,
      path: process.env.TEST_CAPTURE_DIR + '/detail.png',
    });
  await page.goBack();
  await check();
  await page.setViewportSize({ width: 375, height: 760 });
  await page.getByRole('button', { name: 'クリア' }).click();
  await expect(page.locator('tbody tr')).toHaveCount(20);
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(375);
  expect(
    await page.locator('.table').evaluate((t) => t.scrollWidth > t.clientWidth),
  ).toBe(true);
  await expect(page.getByRole('heading', { name: '資産一覧' })).toBeFocused();
  await page.keyboard.press('Tab');
  await expect(page.getByRole('link', { name: '資産登録' })).toBeFocused();
});

for (const member of [true, false]) {
  test(
    'discard previous history after ' +
      (member ? 'account switch' : 'same user login'),
    async ({ page, users, context }) => {
      await login(page, users.password);
      await seed(page, users, 1);
      await page.getByRole('searchbox').fill('old-condition');
      await page.getByRole('button', { name: '検索', exact: true }).click();
      await expect(
        page.getByText('条件に一致する資産はありません。'),
      ).toBeVisible();
      await page.getByRole('link', { name: 'アカウント' }).click();
      await expect(
        page.getByRole('heading', { name: 'アカウント' }),
      ).toBeVisible();
      const other = await context.newPage();
      await other.goto('/#/account');
      await other.getByRole('button', { name: 'ログアウト' }).click();
      await expect(
        page.getByRole('heading', { name: 'ログイン' }),
      ).toBeVisible();
      const urls = observe(page);
      await login(other, member ? users.other : users.password, member);
      await expect(
        page.getByText(
          member ? '別の検証利用者 (MEMBER)' : '検証管理者 (ADMIN)',
        ),
      ).toBeVisible();
      await page.goBack();
      await expect(page.getByRole('link', { name: 'EQ-001' })).toBeVisible();
      await expect(page.getByRole('searchbox')).toHaveValue('');
      expect(urls.length).toBeGreaterThan(0);
      expect(
        urls.every(
          (u) => !u.searchParams.has('q') && !u.href.includes('old-condition'),
        ),
      ).toBe(true);
      if (member) {
        await expect(page.getByRole('link', { name: '資産登録' })).toHaveCount(
          0,
        );
        await page.getByRole('link', { name: 'EQ-001' }).click();
        await expect(page.getByText('開発用ノートPC')).toBeVisible();
        await expect(page.getByRole('link', { name: '編集' })).toHaveCount(0);
        for (const suffix of ['new', Object.keys(users.assets)[0] + '/edit']) {
          await page.goto('/' + list + '/' + suffix);
          await expect(
            page.getByRole('heading', {
              name: 'この操作は許可されていません。',
            }),
          ).toBeVisible();
          await expect(page.getByRole('button', { name: '保存' })).toHaveCount(
            0,
          );
        }
      }
    },
  );
}

test('persisted lifecycle events hold requests until confirmation and discard a delayed result', async ({
  page,
  users,
}) => {
  await login(page, users.password);
  await seed(page, users, 1);
  const urls = observe(page);
  await page.goto('/#/assets?q=unverified');
  await expect(page.getByText('EQ-001')).toBeVisible();
  expect(urls.length).toBeGreaterThan(0);
  expect(urls.every((u) => !u.searchParams.has('q'))).toBe(true);
  // Delay delivery to the client after the real fetch has completed.
  await page.evaluate(() => {
    const read = Response.prototype.json;
    Response.prototype.json = async function () {
      const data = await read.call(this);
      if (new URL(this.url).searchParams.get('q') === 'EQ-001') {
        Response.prototype.json = read;
        await new Promise<void>((resolve) => {
          window.addEventListener('deliver-list', () => resolve(), {
            once: true,
          });
          document.body.dataset.held = 'yes';
        });
      }
      return data;
    };
  });
  await page.getByRole('searchbox').fill('EQ-001');
  await page.getByRole('button', { name: '検索', exact: true }).click();
  await expect(page.locator('body')).toHaveAttribute('data-held', 'yes');
  await page.evaluate(() =>
    window.dispatchEvent(
      new PageTransitionEvent('pagehide', { persisted: true }),
    ),
  );
  await expect(page.getByRole('searchbox')).toHaveCount(0);
  const before = urls.length;
  await page.evaluate(
    () =>
      new Promise<void>((locked) => {
        void navigator.locks.request(
          'asset-registry-auth',
          () =>
            new Promise<void>((release) => {
              window.addEventListener('release-auth', () => release(), {
                once: true,
              });
              locked();
            }),
        );
      }),
  );
  await page.evaluate(() =>
    window.dispatchEvent(
      new PageTransitionEvent('pageshow', { persisted: true }),
    ),
  );
  await expect
    .poll(() =>
      page.evaluate(async () =>
        (await navigator.locks.query()).pending?.some(
          (l) => l.name === 'asset-registry-auth',
        ),
      ),
    )
    .toBe(true);
  await page.evaluate(() => window.dispatchEvent(new Event('deliver-list')));
  expect(urls).toHaveLength(before);
  await expect(page.getByText('EQ-001')).toHaveCount(0);
  await page.evaluate(() => window.dispatchEvent(new Event('release-auth')));
  await expect(page.getByText('EQ-001')).toBeVisible();
  expect(urls.length).toBeGreaterThan(before);
  expect(urls.at(-1)?.searchParams.get('q')).toBe('EQ-001');
});

test('missed broadcast and navigation queued during another tab lock', async ({
  page,
  users,
  context,
}) => {
  await page.addInitScript(() =>
    Object.defineProperty(window, 'BroadcastChannel', { value: undefined }),
  );
  await login(page, users.password);
  await page.getByRole('searchbox').fill('private-filter');
  await page.getByRole('button', { name: '検索', exact: true }).click();
  await expect(
    page.getByText('条件に一致する資産はありません。'),
  ).toBeVisible();
  await page.getByRole('link', { name: 'アカウント' }).click();
  await expect(page.getByRole('heading', { name: 'アカウント' })).toBeVisible();
  const urls = observe(page);
  const other = await context.newPage();
  await other.goto('/#/account');
  await other.getByRole('button', { name: 'ログアウト' }).click();
  await expect(other.getByRole('heading', { name: 'ログイン' })).toBeVisible();
  await login(other, users.other, true);
  await other.evaluate(
    () =>
      new Promise<void>((ready) => {
        void navigator.locks.request(
          'asset-registry-auth',
          () =>
            new Promise<void>((release) => {
              window.addEventListener('unlock', () => release(), {
                once: true,
              });
              ready();
            }),
        );
      }),
  );
  await page.goBack();
  await expect(page.getByText('認証状態を確認しています。')).toBeVisible();
  await page.goForward();
  await page.goBack();
  await expect(page.getByRole('searchbox')).toHaveCount(0);
  expect(urls).toHaveLength(0);
  await other.evaluate(() => window.dispatchEvent(new Event('unlock')));
  await expect(page.getByText('別の検証利用者 (MEMBER)')).toBeVisible();
  await expect(page.getByText('資産はまだ登録されていません。')).toBeVisible();
  expect(urls.length).toBeGreaterThan(0);
  expect(urls.every((u) => !u.searchParams.has('q'))).toBe(true);
});

for (const status of [401, 503]) {
  test(
    'restoration final identity response ' + status,
    async ({ page, users }) => {
      await login(page, users.password);
      await seed(page, users, 1);
      await page.getByRole('searchbox').fill('EQ-001');
      await page.getByRole('button', { name: '検索', exact: true }).click();
      await expect(page.getByText('EQ-001')).toBeVisible();
      const urls = observe(page);
      const { csrf_token } = await (
        await page.request.get('/api/v1/auth/csrf')
      ).json();
      let reads = 0;
      await page.route('**/api/v1/auth/me', async (route) => {
        if (++reads !== 2) return route.continue();
        if (status === 503) return route.fulfill({ status, json: {} });
        const logout = await page.request.post('/api/v1/auth/logout', {
          headers: {
            Origin: new URL(page.url()).origin,
            'X-CSRF-Token': csrf_token,
          },
          data: {},
        });
        expect(logout.status()).toBe(204);
        const response = await route.fetch();
        expect(response.status()).toBe(401);
        await route.fulfill({ response });
      });
      await page.evaluate(() =>
        window.dispatchEvent(new PageTransitionEvent('pageshow')),
      );
      if (status === 401) {
        await expect(
          page.getByRole('heading', { name: 'ログイン' }),
        ).toBeVisible();
        await expect(page.getByText('再試行')).toHaveCount(0);
      } else {
        await expect(page.getByText('再試行')).toBeVisible();
        await expect(
          page.getByRole('heading', { name: 'ログイン' }),
        ).toHaveCount(0);
      }
      expect(reads).toBe(2);
      expect(urls).toHaveLength(0);
      await expect(page.getByText('EQ-001')).toHaveCount(0);
      expect(new URL(page.url()).hash).toBe(list);
    },
  );
}
test('form boundaries and error description', async ({ page, users }) => {
  await login(page, users.password);
  await expect(page.getByRole('combobox')).toHaveCSS(
    'border-top-color',
    'rgb(112, 134, 154)',
  );
  await page.getByRole('link', { name: '資産登録' }).click();
  const code = page.getByLabel('管理番号', { exact: true });
  for (const control of [code, page.getByLabel('備考', { exact: true })])
    await expect(control).toHaveCSS('border-top-color', 'rgb(112, 134, 154)');
  await page.keyboard.press('Tab');
  await expect(code).toBeFocused();
  await expect(code).toHaveCSS('outline-color', 'rgb(26, 113, 204)');
  await expect(code).toHaveCSS('outline-width', '3px');
  await page.getByRole('button', { name: '保存' }).click();
  await expect(code).toHaveCSS('border-top-color', 'rgb(173, 55, 55)');
  await expect(code).toHaveAccessibleDescription(/管理番号を入力してください/);
  await expect(code).toBeFocused();
});

test('dashboard counts, fresh filter requests, history and keyboard on both roles', async ({
  page,
  users,
}) => {
  await login(page, users.password, false, false);
  const total = page.getByRole('button', { name: /資産総数/ });
  await expect(total).toContainText('0件');
  await expect(page.locator('.counts strong')).toHaveText([
    '0件',
    '0件',
    '0件',
    '0件',
  ]);
  await seed(page, users, 6);
  await page.reload();
  await expect(total).toContainText('6件');
  if (process.env.TEST_CAPTURE_DIR)
    await page.screenshot({
      path: process.env.TEST_CAPTURE_DIR + '/dashboard.png',
    });
  await total.click();
  await page.getByRole('searchbox').fill('EQ-003');
  await page.getByLabel('カテゴリ').fill('端末');
  await page.getByRole('button', { name: '検索', exact: true }).click();
  await expect(page.locator('tbody tr')).toHaveCount(1);
  await page.getByRole('link', { name: 'ダッシュボード' }).click();
  await expect(total).toBeVisible();
  await page.setViewportSize({ width: 375, height: 740 });
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(375);
  await expect(
    page.getByRole('heading', { name: 'ダッシュボード' }),
  ).toBeFocused();
  await page.keyboard.press('Tab');
  await expect(total).toBeFocused();
  await expect(total).toHaveCSS('outline-width', '3px');
  const urls = observe(page);
  for (const [label, status] of [
    ['資産総数', ''],
    ['利用可能', 'AVAILABLE'],
    ['貸出中', 'ON_LOAN'],
    ['メンテナンス中', 'MAINTENANCE'],
    ['廃棄・除籍済み', 'RETIRED'],
  ] as const) {
    urls.length = 0;
    await page.getByRole('button', { name: new RegExp(label) }).press('Enter');
    if (!status || status === 'AVAILABLE')
      await expect(page.locator('tbody tr')).toHaveCount(6);
    else
      await expect(
        page.getByText('条件に一致する資産はありません。'),
      ).toBeVisible();
    const query = { page: '1', page_size: '20', ...(status ? { status } : {}) };
    expect(urls.length).toBeGreaterThan(0);
    for (const u of urls)
      expect(Object.fromEntries(u.searchParams)).toEqual(query);
    await page.goBack();
    await expect(total).toContainText('6件');
  }
  await page.goForward();
  await expect(
    page.getByText('条件に一致する資産はありません。'),
  ).toBeVisible();
  await page.reload();
  await expect(page.getByRole('combobox')).toHaveValue('RETIRED');
  await expect(
    page.getByText('条件に一致する資産はありません。'),
  ).toBeVisible();
  expect(urls.at(-1)?.searchParams.get('status')).toBe('RETIRED');
  await page.getByRole('button', { name: 'ログアウト' }).click();
  await expect(page.getByRole('heading', { name: 'ログイン' })).toBeVisible();
  await login(page, users.other, true, false);
  await expect(total).toContainText('6件');
  await expect(page.locator('.counts strong')).toHaveText([
    '6件',
    '0件',
    '0件',
    '0件',
  ]);
  await page.getByRole('button', { name: /利用可能/ }).click();
  await expect(page.locator('tbody tr')).toHaveCount(6);
  await page.goto('/#/dashboard');
  await expect(total).toContainText('6件');
});

test('dashboard failure is distinct from zero and logout clears the counts', async ({
  page,
  users,
  context,
}) => {
  await page.route('**/api/v1/dashboard', (route) => route.abort(), {
    times: 1,
  });
  await login(page, users.password, false, false);
  await expect(page.getByRole('alert')).toContainText('通信に失敗');
  await expect(page.locator('.overview')).toHaveCount(0);
  await page.getByRole('button', { name: '再試行' }).click();
  await expect(page.getByText('資産はまだ登録されていません。')).toBeVisible();
  const other = await context.newPage();
  await other.goto('/#/account');
  await other.getByRole('button', { name: 'ログアウト' }).click();
  await expect(page.getByRole('heading', { name: 'ログイン' })).toBeVisible();
  await expect(page.locator('.overview')).toHaveCount(0);
});

test('a late dashboard cannot restore counts after another tab changes user', async ({
  page,
  users,
  context,
}) => {
  await login(page, users.password, false, false);
  await expect(page.getByText('資産はまだ登録されていません。')).toBeVisible();
  const other = await context.newPage();
  await other.goto('/#/account');
  await expect(other.getByRole('button', { name: 'ログアウト' })).toBeVisible();
  await page.evaluate(() => {
    const read = Response.prototype.json;
    Response.prototype.json = async function () {
      const data = await read.call(this);
      if (new URL(this.url).pathname === '/api/v1/dashboard') {
        Response.prototype.json = read;
        await new Promise<void>((resolve) => {
          window.addEventListener('deliver-dashboard', () => resolve(), {
            once: true,
          });
          document.body.dataset.dashboard = 'held';
        });
        document.body.dataset.dashboard = 'released';
      }
      return data;
    };
    window.dispatchEvent(new PageTransitionEvent('pageshow'));
  });
  await expect(page.locator('body')).toHaveAttribute('data-dashboard', 'held');
  await seed(other, users, 1);
  await other.getByRole('button', { name: 'ログアウト' }).click();
  await expect(page.getByRole('heading', { name: 'ログイン' })).toBeVisible();
  await login(other, users.other, true, false);
  await expect(page.getByText('別の検証利用者 (MEMBER)')).toBeVisible();
  await page.getByRole('link', { name: 'ダッシュボード' }).click();
  const total = page.getByRole('button', { name: /資産総数/ });
  await expect(total).toContainText('1件');
  await page.evaluate(() =>
    window.dispatchEvent(new Event('deliver-dashboard')),
  );
  await expect(page.locator('body')).toHaveAttribute(
    'data-dashboard',
    'released',
  );
  await page.evaluate(
    () =>
      new Promise<void>((done) =>
        requestAnimationFrame(() => requestAnimationFrame(() => done())),
      ),
  );
  await expect(total).toContainText('1件');
  await expect(page.getByText('資産はまだ登録されていません。')).toHaveCount(0);
});

test('fixture reconciles confirmed state operations through API responses', async ({
  page,
  users,
}) => {
  await login(page, users.password);
  await seed(page, users, 1);
  const asset = Object.keys(users.assets)[0];
  if (!asset) throw new Error('Missing fixture asset');
  for (const op of [
    'checkout',
    'return',
    'start-maintenance',
    'end-maintenance',
    'retire',
  ] as const)
    await users.transition(page, asset, op);
  expect(
    (await (await page.request.get(path + '/' + asset)).json()).status,
  ).toBe('RETIRED');
});

const button = (p: Page, name: string) =>
  p.getByRole('button', { name, exact: true });
async function detail(p: Page, id: string) {
  await p.goto('/#/assets/' + id);
  await expect(
    p.getByRole('heading', { name: '貸出・状態管理' }),
  ).toBeVisible();
}
async function prepare(p: Page, users: Users, count = 1) {
  await login(p, users.password);
  await seed(p, users, count);
  await users.observe(p);
  const ids = Object.keys(users.assets);
  await detail(p, ids[0]!);
  return ids;
}
async function operate(p: Page, name: string) {
  await button(p, name === '貸出' ? '自分に貸し出す' : name).press('Enter');
  await button(p, name + 'を確定').press('Enter');
  await expect(p.getByText(name + 'が完了しました。')).toBeVisible();
  await expect(
    p.getByRole('heading', { name: '貸出・状態管理' }),
  ).toBeVisible();
}
async function checkCount(p: Page, label: string, code: string) {
  await p.getByRole('link', { name: 'ダッシュボード' }).click();
  const count = p.getByRole('button', { name: new RegExp(label) });
  await expect(count).toContainText('1件');
  await count.click();
  await expect(p.locator('tbody tr')).toHaveCount(1);
  await p.getByRole('link', { name: code }).click();
}
async function account(p: Page, id: string) {
  await p.getByRole('link', { name: 'アカウント' }).click();
  await expect(p.locator('.account code')).toHaveText(id);
}
test('loan UI: keyboard, cancellation, maintenance, retirement and counts', async ({
  page,
  users,
}) => {
  const [, second] = await prepare(page, users, 2);
  await page.setViewportSize({ width: 375, height: 790 });
  await button(page, '除籍').press('Enter');
  await expect(button(page, '取消')).toBeFocused();
  await expect(page.getByText('除籍すると復元できません。')).toBeVisible();
  await page.keyboard.press('Enter');
  await expect(button(page, '除籍')).toBeFocused();
  await operate(page, 'メンテナンス開始');
  await checkCount(page, 'メンテナンス中', 'EQ-001');
  await operate(page, 'メンテナンス終了');
  await operate(page, '除籍');
  await expect(page.locator('.movement button')).toHaveCount(0);
  await expect(page.getByRole('link', { name: '編集' })).toBeVisible();
  await checkCount(page, '廃棄・除籍済み', 'EQ-001');
  await detail(page, second!);
  await operate(page, 'メンテナンス開始');
  await operate(page, '除籍');
  await expect(page.locator('.movement button')).toHaveCount(0);
});

test.describe('loan UI: namesakes', () => {
  test.use({ sameName: true });
  test('UUID on another page, cancel then confirm and verify exact borrower', async ({
    page,
    users,
  }) => {
    const [asset] = await prepare(page, users);
    const [admin, member] = users.ids();
    await account(page, admin!);
    await detail(page, asset!);
    await page.setViewportSize({ width: 375, height: 800 });
    let posts = 0;
    page.on('request', (r) => {
      if (r.url().endsWith('/checkout')) posts++;
    });
    await button(page, '貸出').click();
    await page.getByLabel('表示名').fill('検証管理者');
    await page.getByLabel('表示件数').selectOption('1');
    await button(page, '候補を検索').click();
    await expect(page.locator('.candidate')).toHaveCount(1);
    await button(page, '次へ').click();
    await expect(page.getByText(/2 \/ 2 ページ/)).toBeVisible();
    const chosen = await page.locator('.candidate code').innerText();
    expect([admin, member]).toContain(chosen);
    expect(
      await page.evaluate(() => JSON.stringify(history.state) + location.hash),
    ).not.toContain('検証管理者');
    await page.locator('.candidate').press('Enter');
    await expect(page.locator('.movement code')).toHaveText(chosen);
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBeLessThanOrEqual(375);
    await button(page, '取消').click();
    expect(posts).toBe(0);
    await expect(page.getByLabel('表示名')).toBeFocused();
    await page.getByLabel('表示件数').selectOption('1');
    await button(page, '候補を検索').click();
    await expect(page.locator('.candidate')).toHaveCount(1);
    await button(page, '次へ').click();
    await page.locator('.candidate').filter({ hasText: chosen }).click();
    const sent = page.waitForRequest((r) => r.url().endsWith('/checkout'));
    await button(page, '貸出を確定').click();
    expect((await sent).postDataJSON().borrower_id).toBe(chosen);
    await expect(button(page, '返却')).toBeVisible();
    await expect(page.locator('.movement code')).toHaveText(chosen);
    expect(Object.values(users.loans)[0]?.borrower).toBe(chosen);
    expect(posts).toBe(1);
    await operate(page, '返却');
  });
});

test('loan UI: candidate disabled after selection', async ({ page, users }) => {
  await prepare(page, users);
  await button(page, '貸出').click();
  await page.locator('.candidate').filter({ hasText: users.ids()[1]! }).click();
  await expect(button(page, '貸出を確定')).toBeVisible();
  users.disableMember();
  const rejected = page.waitForResponse((r) => r.url().endsWith('/checkout'));
  await button(page, '貸出を確定').click();
  expect((await rejected).status()).toBe(409);
  await expect(page.getByRole('alert')).toContainText('選び直して');
  await expect(page.locator('.candidate')).toHaveCount(1);
  await expect(page.locator('.candidate')).toContainText(users.ids()[0]!);
  await expect(button(page, '貸出を確定')).toHaveCount(0);
  expect(Object.keys(users.loans)).toHaveLength(0);
});

test('loan UI: both roles, proxy, own return, privacy and history', async ({
  page,
  users,
}) => {
  const [asset, other] = await prepare(page, users, 2);
  const [admin, member] = users.ids();
  for (const id of [admin!, member!]) {
    await button(page, '貸出').click();
    await page.locator('.candidate').filter({ hasText: id }).click();
    if (id === member && process.env.TEST_CAPTURE_DIR)
      await page.screenshot({
        path: process.env.TEST_CAPTURE_DIR + '/m3-03-confirm.png',
        fullPage: true,
      });
    await button(page, '貸出を確定').click();
    await expect(button(page, '返却')).toBeVisible();
    if (id === admin) {
      await checkCount(page, '貸出中', 'EQ-001');
      await detail(page, other!);
    }
  }
  await page.getByRole('link', { name: '貸出履歴' }).click();
  await expect(page.locator('article')).toHaveCount(2);
  await page.getByLabel('1ページの件数').selectOption('1');
  await expect(page.locator('article')).toHaveCount(1);
  await button(page, '次へ').click();
  await expect(page.locator('article')).toContainText('EQ-001');
  await page.goBack();
  await expect(page.locator('article')).toContainText('EQ-002');
  await page.goForward();
  await expect(page.locator('article')).toContainText('EQ-001');
  await button(page, '前へ').click();
  await expect(page.locator('article')).toContainText('EQ-002');
  await page.locator('article a').first().click();
  await operate(page, '返却');
  await checkCount(page, '利用可能', 'EQ-002');
  await page.getByRole('link', { name: '貸出履歴' }).click();
  await expect(page.locator('article')).toHaveCount(2);
  if (process.env.TEST_CAPTURE_DIR)
    await page.screenshot({
      path: process.env.TEST_CAPTURE_DIR + '/m3-03-loans.png',
      fullPage: true,
    });
  await button(page, 'ログアウト').click();
  await expect(button(page, 'ログイン')).toBeVisible();
  await login(page, users.other, true);
  await account(page, member!);
  let queries = 0;
  page.on('request', (r) => {
    if (r.url().includes('/borrowers')) queries++;
  });
  await detail(page, asset!);
  await expect(page.locator('.movement')).not.toContainText(admin!);
  await expect(page.locator('.movement')).not.toContainText('検証管理者');
  await expect(page.locator('.movement')).not.toContainText('日本時間');
  await expect(page.locator('.movement button')).toHaveCount(0);
  await detail(page, other!);
  await operate(page, '貸出');
  await operate(page, '返却');
  expect(queries).toBe(0);
  await page.getByRole('link', { name: '貸出履歴' }).click();
  await expect(
    page.getByRole('heading', { name: '自分の貸出履歴' }),
  ).toBeVisible();
  await expect(page.locator('article')).toHaveCount(2);
  await expect(page.locator('article').first()).toContainText('返却済み');
  await expect(page.getByText(/EQ-001/)).toHaveCount(0);
  await page.reload();
  await expect(page.locator('article')).toHaveCount(2);
});

test('loan UI: two tabs reject stale transition and edit', async ({
  page,
  users,
  context,
}) => {
  const [id] = await prepare(page, users);
  const second = await context.newPage();
  await users.observe(second);
  await detail(second, id!);
  await button(second, '除籍').click();
  await operate(page, 'メンテナンス開始');
  await button(second, '除籍を確定').click();
  await expect(second.getByRole('alert')).toContainText('選び直して');
  await expect(button(second, 'メンテナンス終了')).toBeVisible();
  await second.getByRole('link', { name: '編集' }).click();
  await second.getByLabel('カテゴリ', { exact: true }).fill('PC');
  await operate(page, 'メンテナンス終了');
  const finish = users.begin(
    'asset.updated',
    { previous_version: 2, new_version: 3, changed_fields: ['category'] },
    id,
  );
  const refused = second.waitForResponse(
    (r) => r.request().method() === 'PATCH',
  );
  await button(second, '保存').click();
  await finish(await refused);
  expect((await refused).status()).toBe(409);
  await expect(button(second, '最新の内容を取得')).toBeVisible();
  await detail(second, id!);
  await operate(second, '除籍');
});

test('loan UI: simulated loss before upstream dispatch, no retry', async ({
  page,
  users,
}) => {
  await prepare(page, users);
  let blocked = 0;
  await page.route('**/checkout', async (route) => {
    blocked++;
    await route.abort();
  });
  await button(page, '貸出').click();
  await page.locator('.candidate').first().click();
  await button(page, '貸出を確定').click();
  await expect(page.getByRole('alert')).toContainText('結果を確認できません');
  await expect(page.getByText('貸出履歴はありません。')).toBeVisible();
  await expect(button(page, '貸出')).toBeVisible();
  expect(blocked).toBe(1);
  expect(Object.keys(users.loans)).toHaveLength(0);
});

test('loan UI: same account signs in again during borrower confirmation', async ({
  page,
  users,
  context,
}) => {
  const [asset] = await prepare(page, users);
  const other = await context.newPage();
  await other.goto('/#/account');
  await expect(other.locator('.account code')).toHaveText(users.ids()[0]!);
  let posts = 0,
    searches = 0;
  page.on('request', (r) => {
    if (r.url().endsWith('/checkout')) posts++;
    if (new URL(r.url()).searchParams.get('q') === '別の検証') searches++;
  });
  await button(page, '貸出').click();
  await page.getByLabel('表示名').fill('別の検証');
  await button(page, '候補を検索').click();
  await expect(page.locator('.candidate')).toHaveCount(1);
  await page.locator('.candidate').click();
  await expect(button(page, '貸出を確定')).toBeVisible();
  await button(other, 'ログアウト').click();
  await expect(button(page, 'ログイン')).toBeVisible();
  await login(other, users.password);
  await expect(button(page, 'ログアウト')).toBeVisible();
  await expect(button(page, '貸出を確定')).toHaveCount(0);
  await expect(page.getByText(users.ids()[1]!)).toHaveCount(0);
  await detail(page, asset!);
  await button(page, '貸出').click();
  await expect(page.getByLabel('表示名')).toHaveValue('');
  await expect(page.locator('.candidate')).toHaveCount(2);
  expect(posts).toBe(0);
  expect(searches).toBe(1);
});

test('loan UI: discard delayed history across a real account switch', async ({
  page,
  users,
  context,
}) => {
  await prepare(page, users);
  await button(page, '貸出').click();
  await page.locator('.candidate').filter({ hasText: users.ids()[0]! }).click();
  await button(page, '貸出を確定').click();
  await expect(button(page, '返却')).toBeVisible();
  const other = await context.newPage();
  await other.goto('/#/account');
  const ready = barrier();
  const release = barrier();
  const done = barrier();
  await page.route(
    '**/api/v1/loans?*',
    async (route) => {
      const response = await route.fetch();
      ready.resolve();
      await release.promise;
      try {
        await route.fulfill({ response });
      } finally {
        done.resolve();
      }
    },
    { times: 1 },
  );
  await page.getByRole('link', { name: '貸出履歴' }).click();
  await ready.promise;
  await expect(page.getByText('履歴を読み込んでいます…')).toBeVisible();
  await button(other, 'ログアウト').click();
  await expect(button(page, 'ログイン')).toBeVisible();
  await login(other, users.other, true);
  await expect(page.getByText('別の検証利用者 (MEMBER)')).toBeVisible();
  release.resolve();
  await done.promise;
  await page.getByRole('link', { name: '貸出履歴' }).click();
  await expect(page.getByText('貸出履歴はありません。')).toBeVisible();
  await expect(page.getByText(users.ids()[0]!)).toHaveCount(0);
  await expect(page.locator('article')).toHaveCount(0);
});
function barrier() {
  let resolve!: () => void;
  const promise = new Promise<void>((r) => {
    resolve = r;
  });
  return { promise, resolve };
}

test('two committed operations with lost downstream responses refresh independent histories', async ({
  page,
  users,
}) => {
  await login(page, users.password);
  await seed(page, users, 1);
  const asset = Object.keys(users.assets)[0]!;
  const upstream: string[] = [];
  await users.observe(page, async (result) => {
    expect(result.status()).toBe(200);
    const data = await result.json();
    expect(data.id).toBe(asset);
    expect(data.version).toBe(upstream.length + 2);
    expect(data.status).toBe(upstream.length ? 'AVAILABLE' : 'ON_LOAN');
    expect(data.updated_at).toMatch(
      /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{6})?Z$/,
    );
    const request = result.headers()['x-request-id'];
    expect(request).toBeTruthy();
    upstream.push(request!);
  });
  const calls: string[] = [];
  page.on('request', (r) => {
    const url = new URL(r.url());
    if (url.pathname === path + '/' + asset) calls.push('detail');
    if (url.pathname === '/api/v1/loans') calls.push('history');
    if (r.method() === 'POST') calls.push(url.pathname.split('/').pop()!);
  });
  const waiting = barrier(),
    resume = barrier();
  let reads = 0;
  await page.route('**/api/v1/loans?*', async (route) => {
    const response = await route.fetch();
    expect(response.status()).toBe(200);
    const { items, total } = await response.json();
    expect(total).toBe(1);
    const [loan] = items;
    expect(loan.asset.id).toBe(asset);
    expect(loan.borrower.id).toBe(users.ids()[0]);
    expect(loan.id).toBe(Object.keys(users.loans)[0]);
    if (++reads === 2) {
      expect(loan.returned_at).toBeTruthy();
      waiting.resolve();
      await resume.promise;
    } else expect(loan.returned_at).toBeNull();
    await route.fulfill({ response });
  });
  await detail(page, asset);
  await button(page, '貸出').click();
  await page.locator('.candidate').filter({ hasText: users.ids()[0]! }).click();
  await button(page, '貸出を確定').click();
  await expect(page.getByRole('alert')).toContainText('結果を確認できません');
  await expect(page.locator('article')).toContainText('貸出中');
  await expect(button(page, '返却')).toBeVisible();
  expect(calls[0]).toBe('detail');
  expect(calls[1]).toBe('checkout');
  expect(calls.slice(2).sort()).toEqual(['detail', 'history']);
  // Use a separate tab so the original detail and history remain mounted.
  const observer = await page.context().newPage();
  try {
    await detail(observer, asset);
    await checkDistribution(observer, asset, 'ON_LOAN');
  } finally {
    await observer.close();
  }
  await button(page, '返却').click();
  await button(page, '返却を確定').click();
  await waiting.promise;
  try {
    await expect(page.getByText('履歴を読み込んでいます…')).toBeVisible();
    await expect(page.locator('article')).toHaveCount(0);
    await expect(page.getByText(/全 1 件/)).toHaveCount(0);
  } finally {
    resume.resolve();
  }
  await expect(page.getByRole('alert')).toContainText('結果を確認できません');
  await expect(page.locator('article')).toContainText('返却済み');
  await expect(button(page, '貸出')).toBeVisible();
  await expect(page.getByText('利用可能', { exact: true })).toBeVisible();
  await expect(page.getByText(/完了しました/)).toHaveCount(0);
  expect(calls[4]).toBe('return');
  expect(calls.slice(5).sort()).toEqual(['detail', 'history']);
  expect(new Set(upstream).size).toBe(2);
  await checkDistribution(page, asset, 'AVAILABLE');
  expect(calls.filter((x) => x === 'checkout' || x === 'return')).toEqual([
    'checkout',
    'return',
  ]);
  expect(Object.values(users.loans)).toEqual([
    {
      asset,
      actor: users.ids()[0],
      borrower: users.ids()[0],
      returned: users.ids()[0],
      checkout_request: upstream[0],
      return_request: upstream[1],
    },
  ]);
});

for (const updated_at of ['2026-02-30T10:00:00Z', '2026-12-01T10:00:00']) {
  test(
    'mock invalid successful checkout time ' + updated_at,
    async ({ page, users }) => {
      const [id] = await prepare(page, users);
      const calls: string[] = [];
      page.on('request', (r) => {
        const u = new URL(r.url());
        if (u.pathname === path + '/' + id) calls.push('detail');
        if (u.pathname === '/api/v1/loans') calls.push('history');
        if (r.method() === 'POST') calls.push('post');
      });
      // Last registered handler runs first. No upstream write or ledger confirmation.
      await page.route('**/checkout', (route) =>
        route.fulfill({
          status: 200,
          json: { id, version: 2, status: 'ON_LOAN', updated_at },
        }),
      );
      await button(page, '貸出').click();
      await page.locator('.candidate').first().click();
      await button(page, '貸出を確定').click();
      await expect(page.getByRole('alert')).toContainText(
        '結果を確認できません',
      );
      await expect(page.getByText('貸出履歴はありません。')).toBeVisible();
      await expect(button(page, '貸出')).toBeVisible();
      await expect(page.getByText(/完了しました/)).toHaveCount(0);
      expect(calls.sort()).toEqual(['detail', 'history', 'post']);
      expect(users.loans).toEqual({});
    },
  );
}

// One asset, no concurrent writes. Expectations come from the scenario, not the API.
const labels = {
  AVAILABLE: '利用可能',
  ON_LOAN: '貸出中',
  MAINTENANCE: 'メンテナンス中',
  RETIRED: '廃棄・除籍済み',
} as const;
type State = keyof typeof labels;

async function checkDistribution(p: Page, id: string, state: State) {
  const counts = { AVAILABLE: 0, ON_LOAN: 0, MAINTENANCE: 0, RETIRED: 0 };
  counts[state] = 1;
  const dashboard = await p.request.get('/api/v1/dashboard');
  expect(await dashboard.json()).toEqual({ total: 1, by_status: counts });
  for (const status of ['', ...Object.keys(labels)]) {
    await p.getByRole('link', { name: 'ダッシュボード' }).click();
    const card = p.locator(
      status ? '.card:has(.' + status + ') strong' : '.summary-total strong',
    );
    const n = !status || status === state ? 1 : 0;
    await expect(card).toHaveText(n + '件');
    const response = p.waitForResponse(
      (r) =>
        new URL(r.url()).pathname === path && r.request().method() === 'GET',
    );
    await card.click();
    const result = await response;
    expect(new URL(result.url()).searchParams.get('status')).toBe(
      status || null,
    );
    expect(await result.json()).toMatchObject({
      total: n,
      items: n ? [{ id, status: state }] : [],
    });
    if (n) await expect(p.locator('tbody tr')).toContainText([labels[state]]);
    else
      await expect(
        p.getByText('条件に一致する資産はありません。'),
      ).toBeVisible();
  }
}

for (const maintenance of [false, true]) {
  test(
    'cross-check state, loans, audit and both dashboards before retirement from ' +
      (maintenance ? 'maintenance' : 'available'),
    async ({ page, users, browser, baseURL }) => {
      test.setTimeout(120_000);
      const [asset] = await prepare(page, users);
      if (!asset) throw new Error('Missing fixture asset');
      const id = asset;
      const member = await browser.newPage({ baseURL });
      try {
        await login(member, users.other, true);
        await users.observe(member);
        const steps: [Page, string, string, State][] = maintenance
          ? [
              [page, 'メンテナンス開始', 'start-maintenance', 'MAINTENANCE'],
              [page, '除籍', 'retire', 'RETIRED'],
            ]
          : [
              [member, '貸出', 'checkout', 'ON_LOAN'],
              [page, '返却', 'return', 'AVAILABLE'],
              [page, 'メンテナンス開始', 'start-maintenance', 'MAINTENANCE'],
              [page, 'メンテナンス終了', 'end-maintenance', 'AVAILABLE'],
              [page, '除籍', 'retire', 'RETIRED'],
            ];
        let version = 1;
        let updated_at = (
          await (await page.request.get(path + '/' + id)).json()
        ).updated_at;
        async function inspect(status: State) {
          const hasHistory = !maintenance && version >= 2;
          for (const p of [page, member]) {
            const data = await (await p.request.get(path + '/' + id)).json();
            expect(data).toMatchObject({ id, status, version, updated_at });
            if (status === 'ON_LOAN') {
              if (p === member)
                expect(data.current_loan).toEqual({ is_mine: true });
              else expect(data.current_loan.borrower.id).toBe(users.ids()[1]);
            } else expect(data.current_loan).toBeNull();
            await detail(p, id);
            await expect(p.locator('.badge.' + status).first()).toHaveText(
              labels[status],
            );
            const history = await (await p.request.get('/api/v1/loans')).json();
            expect(history.total).toBe(Number(hasHistory));
            expect(history.items).toHaveLength(history.total);
            await p.getByRole('link', { name: '貸出履歴' }).click();
            if (hasHistory) {
              const loan = history.items[0];
              expect(loan.id).toBe(Object.keys(users.loans)[0]);
              expect(p === member ? loan.borrower : loan.borrower.id).toBe(
                p === member ? 'SELF' : users.ids()[1],
              );
              expect(loan.returned_at === null).toBe(status === 'ON_LOAN');
              await expect(p.locator('article')).toContainText('EQ-001');
              await expect(p.locator('article .badge')).toHaveText(
                status === 'ON_LOAN' ? '貸出中' : '返却済み',
              );
            } else
              await expect(p.getByText('貸出履歴はありません。')).toBeVisible();
            if (p === page)
              users.checkSnapshot({
                id: data.id,
                version,
                status,
                updated_at,
                history: history.items,
              });
            await checkDistribution(p, data.id, status);
          }
        }
        await inspect('AVAILABLE');
        for (const [actor, label, op, status] of steps) {
          await detail(actor, id);
          const [response] = await Promise.all([
            actor.waitForResponse(
              (r) =>
                new URL(r.url()).pathname === path + '/' + id + '/' + op &&
                r.request().method() === 'POST',
            ),
            operate(actor, label),
          ]);
          expect(response.status()).toBe(200);
          expect(response.request().postDataJSON().version).toBe(version);
          const row = await response.json();
          version++;
          expect(row).toMatchObject({ id, version, status });
          expect(typeof row.updated_at).toBe('string');
          if (op === 'checkout' || op === 'return') {
            expect(Object.values(users.loans)).toMatchObject([
              {
                actor: users.ids()[1],
                borrower: users.ids()[1],
                returned: op === 'checkout' ? null : users.ids()[0],
              },
            ]);
          }
          updated_at = row.updated_at;
          await inspect(status);
        }
      } finally {
        await member.close();
      }
    },
  );
}
