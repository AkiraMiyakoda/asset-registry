import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { api } from '../../api/client';
import { AuthPanel } from '../auth/AuthPanel';
import { directory, type Detail, type Row } from './model';
const id = '00000000-0000-4000-8000-000000000001';
const other = '00000000-0000-4000-8000-000000000002';
const path = directory + '/' + id;
const needsDialogStub = !HTMLDialogElement.prototype.showModal;
const epoch = 'a'.repeat(64);
const sample: Detail = {
  id,
  display_name: '管理テスト用',
  email: 'unit@example.com',
  role: 'MEMBER',
  is_active: true,
  created_at: '2026-10-03T00:00:00Z',
  updated_at: '2026-10-03T01:00:00Z',
  edit_token: '00000000-0000-4000-8000-000000000003',
  terminal_on_disable: false,
  disable_blocks_reactivation: false,
  temporary_issue: 'available',
  must_change_password: false,
};
const secret = 'Example only 123 ';
// The list contract omits detail-only fields, including the edit token.
const row: Row = {
  id,
  display_name: sample.display_name,
  email: sample.email,
  role: sample.role,
  is_active: sample.is_active,
};
const page = { total: 1, items: [row], page: 1, page_size: 20 };

// Apply the wire query to synthetic rows, not to the form's current inputs.
function listPage(url: URL, rows: Row[]) {
  const params = url.searchParams;
  const q = (params.get('q') ?? '').toLowerCase();
  const role = params.get('role');
  const active = params.get('is_active');
  const items = rows.filter(
    (u) =>
      (!role || u.role === role) &&
      (!active || String(u.is_active) === active) &&
      [u.display_name, u.email].some((text) => text.toLowerCase().includes(q)),
  );
  return Response.json({ ...page, items, total: items.length });
}
const token = '00000000-0000-4000-8000-000000000004';
const button = (name: string) =>
  screen.getByRole('button', { name }) as HTMLButtonElement;
const click = (name: string) => fireEvent.click(button(name));
function change(name: string, value: string) {
  const el = document.querySelector<HTMLInputElement>('[name="' + name + '"]')!;
  fireEvent.change(el, { target: { value } });
  return el;
}
function fill() {
  const pwd = change('temporary', secret);
  change('repeat', secret);
  click('内容を確認');
  return pwd;
}
// Expectations use the documented wire names, independent of the editor mapper.
const endpoint = '/api/v1/users';
const target = endpoint + '/' + id;
async function expectWrite(
  requests: Request[],
  method: 'POST' | 'PATCH',
  url: string,
  body: Record<string, unknown>,
) {
  expect(requests).toHaveLength(1);
  const request = requests[0]!;
  expect(request.method).toBe(method);
  const actual = new URL(request.url);
  expect(actual.pathname + actual.search + actual.hash).toBe(url);
  expect(request.headers.get('content-type')).toBe('application/json');
  expect(request.headers.get('x-csrf-token')).toBe('unit');
  expect(await request.json()).toStrictEqual(body);
}
function setup(
  hash = path,
  detail = sample,
  write: (r: Request) => Response | Promise<Response> = () =>
    Response.json(
      {
        code: 'EDIT_TOKEN_CONFLICT',
        message: 'mock conflict',
        request_id: '00000000-0000-4000-8000-000000000009',
      },
      { status: 409 },
    ),
  role = 'ADMIN',
  enabled = true,
  forced = false,
  read?: (request: Request) => Response | Promise<Response>,
) {
  history.replaceState({ session_epoch: epoch }, '', hash);
  const actor = {
    user: {
      id: other,
      role,
      email: 'actor@example.com',
      display_name: '操作担当',
      is_active: true,
    },
    session_epoch: epoch,
    must_change_password: forced,
    expires_at: '2030-03-01T12:00:00Z',
  };
  let currentDetail = detail;
  const identityReads: { afterWrites: number; name: string; epoch: string }[] =
    [];
  const calls: Request[] = [];
  const writes: Request[] = [];
  // jsdom lacks native dialog presentation; exercise confirmation logic only.
  const proto = HTMLDialogElement.prototype;
  if (!proto.showModal) {
    Object.defineProperty(proto, 'showModal', {
      configurable: true,
      value: function (this: HTMLDialogElement) {
        this.open = true;
      },
    });
    Object.defineProperty(proto, 'close', {
      configurable: true,
      value: function (this: HTMLDialogElement) {
        this.open = false;
      },
    });
  }
  vi.stubGlobal('navigator', {
    locks: {
      request: (_name: string, _options: unknown, fn: () => unknown) => fn(),
    },
  });
  vi.stubGlobal('fetch', async (req: Request) => {
    const url = new URL(req.url);
    if (
      req.method === 'GET' &&
      url.pathname === '/api/v1/auth/me' &&
      !url.search
    ) {
      // Save scalar values: later fixture updates must not rewrite earlier reads.
      identityReads.push({
        afterWrites: writes.length,
        name: actor.user.display_name,
        epoch: actor.session_epoch,
      });
      return Response.json(actor);
    }
    if (url.pathname.endsWith('/csrf'))
      return Response.json({ csrf_token: 'unit' });
    calls.push(req);
    if (req.method !== 'GET') {
      writes.push(req);
      return write(req);
    }
    if (read) return read(req);
    if (
      url.pathname !== endpoint &&
      (url.pathname !== endpoint + '/' + currentDetail.id || url.search)
    )
      return Response.json(
        { code: 'NOT_FOUND', message: 'mock only', request_id: token },
        { status: 404 },
      );
    return url.pathname === endpoint
      ? listPage(url, [row])
      : Response.json(currentDetail);
  });
  render(<AuthPanel userWrites={enabled ? api : undefined} />);
  return {
    actor,
    identityReads,
    calls,
    writes,
    replaceDetail: (next: Detail) => {
      currentDetail = next;
    },
  };
}
afterEach(() => {
  cleanup();
  if (needsDialogStub) {
    Reflect.deleteProperty(HTMLDialogElement.prototype, 'showModal');
    Reflect.deleteProperty(HTMLDialogElement.prototype, 'close');
  }
  vi.unstubAllGlobals();
  history.replaceState(null, '', '/');
});

it('一般利用者は直リンクでも管理情報を取得しない', async () => {
  const { calls } = setup(path, sample, undefined, 'MEMBER');
  await screen.findByRole('alert');
  expect(screen.queryByRole('link', { name: 'ユーザー管理' })).toBeNull();
  expect(calls).toHaveLength(0);
});
it('変更専用では管理画面を表示しない', async () => {
  const { calls } = setup(path, sample, undefined, 'ADMIN', true, true);

  await waitFor(() => expect(location.hash).toBe('#/account'));
  expect(calls).toHaveLength(0);
});
it('不正な対象は照会しない', async () => {
  const { calls } = setup(directory + '/x/edit');
  await screen.findByRole('alert');
  expect(calls).toHaveLength(0);
});
it('標準起動で実書込みと仮資格入力は停止', async () => {
  const { writes } = setup(
    directory + '/new',
    sample,
    undefined,
    'ADMIN',
    false,
  );
  await screen.findByText('登録');
  expect(button('内容を確認').disabled).toBe(true);
  expect(document.querySelector('[name=temporary]')?.matches(':disabled')).toBe(
    true,
  );
  expect(writes).toHaveLength(0);
});
it('条件を絞り込み、解除する。検索条件はページURL・履歴に残さない', async () => {
  // Each negative control misses exactly one of q, role and is_active.
  const byName: Row = {
    ...row,
    id: '00000000-0000-4000-8000-000000000012',
    display_name: 'UNIT担当',
    email: 'name@example.com',
  };
  const otherName: Row = {
    ...row,
    id: '00000000-0000-4000-8000-000000000010',
    display_name: '一般担当',
    email: 'ordinary@example.com',
  };
  const admin: Row = {
    ...row,
    id: '00000000-0000-4000-8000-000000000011',
    display_name: '担当管理者',
    email: 'admin-unit@example.com',
    role: 'ADMIN',
  };
  const inactive: Row = {
    ...row,
    id: '00000000-0000-4000-8000-000000000005',
    display_name: '休止担当',
    email: 'past-unit@example.com',
    is_active: false,
  };
  const all = [byName, otherName, inactive, admin, row];
  const { calls } = readOnly(directory, (req) =>
    listPage(new URL(req.url), all),
  );
  await screen.findByRole('link', { name: sample.display_name });
  const visibleNames = () =>
    screen
      .getAllByRole('listitem')
      .map((li) => within(li).getByRole('link').textContent);
  expect(visibleNames()).toEqual(all.map((u) => u.display_name));
  change('q', '  unit  ');
  change('role', 'MEMBER');
  change('active', 'true');
  click('検索');
  await waitFor(() => expect(calls).toHaveLength(2));
  const query = new URL(calls[1]!.url).searchParams;
  expect(calls[1]?.method).toBe('GET');
  expect(new URL(calls[1]!.url).pathname).toBe(endpoint);
  expect(Object.fromEntries(query)).toStrictEqual({
    page_size: '20',
    role: 'MEMBER',
    is_active: 'true',
    q: 'unit',
    page: '1',
  });
  expect(location.hash).toBe(directory);
  expect(history.state).toEqual({ session_epoch: epoch });
  await screen.findByRole('link', { name: sample.display_name });
  expect(visibleNames()).toEqual([byName.display_name, sample.display_name]);
  expect(screen.getByText(row.email)).toBeTruthy();
  expect(screen.getByText(byName.email)).toBeTruthy();
  expect(screen.getByRole('status').textContent).toContain('全2件');
  expect([...query.keys()]).toHaveLength(5);
  click('条件をクリア');
  await waitFor(() => expect(calls).toHaveLength(3));
  const clear = new URL(calls[2]!.url);
  expect(clear.searchParams.has('q')).toBe(false);
  expect(calls[2]!.method).toBe('GET');
  expect(clear.pathname).toBe(endpoint);
  expect([...clear.searchParams].sort()).toEqual([
    ['page', '1'],
    ['page_size', '20'],
  ]);
  await screen.findByRole('link', { name: otherName.display_name });
  expect(visibleNames()).toEqual(all.map((u) => u.display_name));
  expect(screen.getByRole('status').textContent).toContain('全5件');
  expect(location.hash).toBe(directory);
  expect(history.state).toEqual({ session_epoch: epoch });
});
it('部分一致だけでは表示せず、状態の切替で該当が0件から1件になる', async () => {
  const onlyInactive: Row = { ...row, is_active: false };
  const { calls } = readOnly(directory, (req) =>
    listPage(new URL(req.url), [onlyInactive]),
  );
  await screen.findByRole('link', { name: row.display_name });
  change('q', '管理');
  change('active', 'true');
  click('検索');
  await screen.findByText('該当するユーザーはいません。');
  expect(screen.queryByRole('link', { name: row.display_name })).toBeNull();
  expect(screen.getByRole('status').textContent).toContain('全0件');
  change('active', 'false');
  click('検索');
  await screen.findByRole('link', { name: row.display_name });
  expect(screen.getByText('一般利用者 ・ 無効')).toBeTruthy();
  expect(calls).toHaveLength(3);
  expect(screen.getByRole('status').textContent).toContain('全1件');
  expect(
    calls.map((r) => new URL(r.url).searchParams.get('is_active')),
  ).toEqual([null, 'true', 'false']);
  expect(calls.map((r) => new URL(r.url).searchParams.get('q'))).toEqual([
    null,
    '管理',
    '管理',
  ]);
});
it('長すぎる検索語を送らない', async () => {
  const { calls } = setup(directory);
  await screen.findByRole('link', { name: sample.display_name });
  change('q', 'あ'.repeat(255));
  click('検索');
  expect(screen.getByRole('alert').textContent).toContain('254');
  expect(calls).toHaveLength(1);
});
it('本人は表示名だけ編集できる', async () => {
  const { writes } = setup(directory + '/' + other, {
    ...sample,
    id: other,
    role: 'ADMIN',
  });
  await screen.findByText('ユーザー詳細（本人）');
  expect(screen.queryByRole('button', { name: '無効化' })).toBeNull();
  click('基本情報を編集');
  await screen.findByText('基本情報の更新');
  expect(document.querySelector('[name=email]')).toBeNull();
  click('内容を確認');
  expect(screen.getByRole('alert').textContent).toContain('変更');
  change('display_name', '本人');
  click('内容を確認');
  click('基本情報の更新を確定');
  await waitFor(() => expect(writes).toHaveLength(1));
  await expectWrite(writes, 'PATCH', endpoint + '/' + other, {
    display_name: '本人',
    edit_token: sample.edit_token,
  });
});
it('本人表示名の更新成功後に同じ認証世代で本人情報と対象詳細を取り直す', async () => {
  const owner: Detail = {
    ...sample,
    id: other,
    role: 'ADMIN',
    display_name: '操作担当',
    email: 'actor@example.com',
  };
  const renamed = {
    ...owner,
    display_name: '変更後の本人',
    edit_token: token,
    updated_at: '2026-10-03T03:00:00Z',
  };
  const detailPath = directory + '/' + owner.id;
  const { actor, calls, writes, identityReads, replaceDetail } = setup(
    detailPath + '/edit',
    owner,
    () => {
      actor.user.display_name = renamed.display_name;
      replaceDetail(renamed);
      return Response.json(renamed, { status: 200 });
    },
  );
  await screen.findByText('基本情報の更新');
  const actorLabel = () =>
    within(screen.getByRole('navigation')).getByText(/\(ADMIN\)$/).textContent;
  expect(actorLabel()).toBe(owner.display_name + ' (ADMIN)');
  expect(screen.getByDisplayValue(owner.display_name)).toBeTruthy();
  change('display_name', renamed.display_name);
  click('内容を確認');
  expect(screen.getByRole('dialog').textContent).toContain(
    owner.display_name + ' → ' + renamed.display_name,
  );
  expect(writes).toHaveLength(0);
  click('基本情報の更新を確定');
  await screen.findByText('ユーザー詳細（本人）');
  expect(location.hash).toBe(detailPath);
  expect(history.state).toEqual({ session_epoch: epoch });
  expect(
    identityReads.some(
      (r) => r.afterWrites === 0 && r.name === owner.display_name,
    ),
  ).toBe(true);
  expect(identityReads.filter((r) => r.afterWrites === 1)).toContainEqual({
    afterWrites: 1,
    name: renamed.display_name,
    epoch,
  });
  expect(actorLabel()).toBe(renamed.display_name + ' (ADMIN)');
  expect(
    screen.getByText(renamed.display_name, { selector: 'strong' }),
  ).toBeTruthy();
  expect(document.body.textContent).not.toContain(owner.display_name);
  expect(screen.queryByRole('dialog')).toBeNull();
  const ownerUrl = endpoint + '/' + owner.id;
  expect(calls.map((r) => [r.method, new URL(r.url).pathname])).toEqual([
    ['GET', ownerUrl],
    ['PATCH', ownerUrl],
    ['GET', ownerUrl],
  ]);
  await expectWrite(writes, 'PATCH', ownerUrl, {
    display_name: renamed.display_name,
    edit_token: owner.edit_token,
  });
});

it.each(['ロール変更', '登録', 'パスワード再設定'])(
  '%s：同じ確認へ2回の確定クリックが届いても送信1件、応答後も再送なし',
  async (action) => {
    const create = action === '登録',
      reset = action === 'パスワード再設定';
    const result: Detail = {
      ...sample,
      role: reset || create ? 'MEMBER' : 'ADMIN',
      must_change_password: create || reset,
      edit_token: token,
    };
    let complete!: (response: Response) => void;
    const held = new Promise<Response>((resolve) => {
      complete = resolve;
    });
    const { writes, calls, replaceDetail } = setup(
      create ? directory + '/new' : path,
      sample,
      () => held,
    );
    await screen.findByText(action);
    if (create) {
      change('display_name', sample.display_name);
      change('email', sample.email);
    } else click(action);
    if (create || reset) fill();
    else click('内容を確認');
    const confirm = button(action + 'を確定');
    const clicks = vi.fn();
    confirm.addEventListener('click', clicks);
    expect(writes).toHaveLength(0);
    // Both clicks reach the mounted button before React removes the dialog.
    // Count entry to preflight too: a later abort must not mask a second intent.
    const locks = vi.spyOn(navigator.locks, 'request');
    act(() => {
      fireEvent.click(confirm);
      expect(confirm.isConnected).toBe(true);
      fireEvent.click(confirm);
    });
    expect(clicks).toHaveBeenCalledTimes(2);
    expect(locks).toHaveBeenCalledTimes(1);
    locks.mockRestore();
    await screen.findByText('処理中です…');
    await waitFor(() => expect(writes).toHaveLength(1));
    expect(screen.queryByRole('dialog')).toBeNull();
    replaceDetail(result);
    await act(async () =>
      complete(Response.json(result, { status: create ? 201 : 200 })),
    );
    await screen.findByText('ユーザー詳細');
    expect(calls.map((c) => c.method)).toEqual(
      create ? ['POST', 'GET'] : ['GET', reset ? 'POST' : 'PATCH', 'GET'],
    );
    if (create)
      await expectWrite(writes, 'POST', endpoint, {
        initial_password: secret,
        display_name: sample.display_name,
        email: sample.email,
        role: 'MEMBER',
      });
    else if (reset)
      await expectWrite(writes, 'POST', target + '/reset-password', {
        edit_token: sample.edit_token,
        temporary_password: secret,
      });
    else
      await expectWrite(writes, 'PATCH', target, {
        edit_token: sample.edit_token,
        role: 'ADMIN',
      });
  },
);
it('基本情報の正規化と編集競合後の再取得', async () => {
  const { writes, calls, replaceDetail } = setup(path + '/edit');
  await screen.findByText('基本情報の更新');
  change('display_name', ' ');
  change('email', 'invalid');
  click('内容を確認');
  expect(screen.getAllByRole('alert')).toHaveLength(2);
  change('display_name', ' 別名 ');
  change('email', 'NEW@example.com');
  const latest = {
    ...sample,
    display_name: '最新テスト用',
    email: 'latest@example.com',
    role: 'ADMIN' as const,
    edit_token: token,
  };
  replaceDetail(latest);
  click('内容を確認');
  click('基本情報の更新を確定');
  await screen.findByRole('alert');
  // The conflict notice precedes completion of the separate, authenticated read.
  await screen.findByText('ユーザー詳細');
  expect(calls.map((r) => r.method)).toEqual(['GET', 'PATCH', 'GET']);
  expect(calls.map((r) => new URL(r.url).pathname)).toEqual([
    target,
    target,
    target,
  ]);
  await screen.findByText(latest.display_name);
  expect(screen.queryByText(sample.display_name)).toBeNull();
  await expectWrite(writes, 'PATCH', target, {
    display_name: '別名',
    email: 'new@example.com',
    edit_token: sample.edit_token,
  });
  expect(screen.queryByRole('dialog')).toBeNull();
  expect(writes).toHaveLength(1);
  click('基本情報を編集');
  await screen.findByText('基本情報の更新');
  expect(screen.getByDisplayValue(latest.email)).toBeTruthy();
  expect(screen.getByDisplayValue(latest.display_name)).toBeTruthy();
  change('display_name', '再選択');
  click('内容を確認');
  const dialog = screen.getByRole('dialog');
  expect(dialog.textContent).toContain(latest.display_name + ' → 再選択');
  expect(dialog.textContent).toContain(latest.email);
  expect(dialog.textContent).toContain('管理者');
  expect(dialog.textContent).not.toContain('new@example.com');
  expect(writes).toHaveLength(1);
  click('基本情報の更新を確定');
  await waitFor(() => expect(writes).toHaveLength(2));
  await expectWrite(writes.slice(1), 'PATCH', target, {
    display_name: '再選択',
    edit_token: token,
  });
  await screen.findByText('ユーザー詳細');
});
it('ロールだけを変更し、最新の対象を再取得する', async () => {
  const saved = { ...sample, role: 'ADMIN' as const, edit_token: token };
  const latest = {
    ...saved,
    display_name: '照会後の対象名',
    edit_token: '00000000-0000-4000-8000-000000000005',
  };
  const { writes, calls, replaceDetail } = setup(path, sample, () =>
    Response.json(saved),
  );
  await screen.findByText('ロール変更');
  click('ロール変更');
  click('内容を確認');
  expect(document.activeElement).toBe(button('取消'));
  replaceDetail(latest);
  click('ロール変更を確定');
  await screen.findByText(/が完了しました/);
  await screen.findByText(latest.display_name);
  expect(screen.getByText(/管理者 ・ 有効/)).toBeTruthy();
  expect(calls.map((r) => [r.method, new URL(r.url).pathname])).toEqual([
    ['GET', target],
    ['PATCH', target],
    ['GET', target],
  ]);
  await expectWrite(writes, 'PATCH', target, {
    role: 'ADMIN',
    edit_token: sample.edit_token,
  });
});
it('登録時は入力検査後に仮資格を一度だけ送信し、詳細へ遷移', async () => {
  const created = {
    ...sample,
    id: '00000000-0000-4000-8000-000000000008',
    must_change_password: true,
  };
  const { writes, calls } = setup(directory + '/new', created, () =>
    Response.json(created, { status: 201 }),
  );
  await screen.findByText('登録');
  change('display_name', sample.display_name);
  change('email', sample.email);
  change('temporary', 'short');
  change('repeat', 'other');
  click('内容を確認');
  expect(screen.queryByRole('dialog')).toBeNull();
  expect(writes).toHaveLength(0);
  const input = fill();
  expect(screen.getByRole('dialog').textContent).not.toContain(secret);
  click('登録を確定');
  expect(input.value).toBe('');
  await screen.findByText('ユーザー詳細');
  expect(location.hash).toBe(directory + '/' + created.id);
  expect(calls.map((r) => [r.method, new URL(r.url).pathname])).toEqual([
    ['POST', endpoint],
    ['GET', endpoint + '/' + created.id],
  ]);
  expect(writes).toHaveLength(1);
  await expectWrite(writes, 'POST', endpoint, {
    initial_password: secret,
    display_name: sample.display_name,
    email: sample.email,
    role: 'MEMBER',
  });
});
it('取消で秘密を破棄し確認起点へ戻す', async () => {
  const { writes } = setup();
  await screen.findByText('パスワード再設定');
  click('パスワード再設定');
  const el = fill();
  click('取消');
  expect(el.value).toBe('');
  expect(writes).toHaveLength(0);
  expect(document.activeElement).toBe(button('内容を確認'));
});
it.each([true, false])(
  '最終発行は明示確認後のみ可能 active=%s',
  async (active) => {
    const { writes } = setup(path, {
      ...sample,
      role: 'ADMIN',
      is_active: active,
      temporary_issue: 'last',
      disable_blocks_reactivation: true,
    });
    const action = active ? 'パスワード再設定' : '再有効化';
    await screen.findByText(action);
    click(action);
    const el = fill();
    expect(screen.getByText(/最後の発行/)).toBeTruthy();
    expect(button(action + 'を確定').disabled).toBe(true);
    expect(writes).toHaveLength(0);
    expect(writes).toHaveLength(0);
    expect(screen.getByRole('dialog').textContent).toContain(
      active ? '管理者' : '一般利用者',
    );
    fireEvent.click(screen.getByRole('checkbox'));
    click(action + 'を確定');
    expect(el.value).toBe('');
    await screen.findByRole('alert');
    expect(writes[0]?.method).toBe(active ? 'POST' : 'PATCH');
    await expectWrite(
      writes,
      active ? 'POST' : 'PATCH',
      active ? target + '/reset-password' : target,
      {
        edit_token: sample.edit_token,
        temporary_password: secret,
        confirm_last_temporary: true,
        ...(active ? {} : { is_active: true }),
      },
    );
  },
);
it.each([true, false])(
  '再発行不能の場合は保守案内だけを表示 active=%s',
  async (active) => {
    setup(path, { ...sample, is_active: active, temporary_issue: 'blocked' });
    await screen.findByText(/保守担当/);
    expect(screen.getByText(/仮パスワードを再発行できません/)).toBeTruthy();
    expect(
      screen.queryByRole('button', { name: /再有効化|パスワード再設定/ }),
    ).toBeNull();
  },
);
it.each([true, false])(
  '復帰不能を明示確認。終端のみ追加フラグ %s',
  async (terminal) => {
    const { writes } = setup(path, {
      ...sample,
      terminal_on_disable: terminal,
      disable_blocks_reactivation: true,
      temporary_issue: 'blocked',
    });
    await screen.findByText('無効化');
    click('無効化');
    click('内容を確認');
    const warning = screen.getByRole('dialog').textContent;
    expect(warning).toContain('再有効化できません');
    expect(warning).not.toContain('一般利用者として復帰');
    expect(warning).not.toContain('新しい仮パスワードが必要');
    expect(warning?.includes('終端に達します')).toBe(terminal);
    expect(writes).toHaveLength(0);
    expect(button('無効化を確定').disabled).toBe(true);
    fireEvent.click(screen.getByRole('checkbox'));
    click('無効化を確定');
    await screen.findByRole('alert');
    await expectWrite(writes, 'PATCH', target, {
      edit_token: sample.edit_token,
      is_active: false,
      ...(terminal ? { confirm_terminal: true } : {}),
    });
  },
);
it.each([503, 200, 0])(
  '応答不明 %s：結果を断定せず再送ゼロ',
  async (status) => {
    const { writes, calls } = setup(path, sample, () => {
      if (!status) throw Error('mock');
      return Response.json({}, { status });
    });
    await screen.findByText('パスワード再設定');
    click('パスワード再設定');
    fill();
    click('パスワード再設定を確定');
    await screen.findByText(/結果を確認できません/);
    await waitFor(() => expect(calls).toHaveLength(3));
    expect(writes).toHaveLength(1);
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(document.body.textContent).not.toContain(secret);
  },
);
it('確認中の利用者切替で入力と対象を破棄', async () => {
  const { actor, writes } = setup();
  await screen.findByText('パスワード再設定');
  click('パスワード再設定');
  const previous = fill();
  actor.session_epoch = 'b'.repeat(64);
  actor.user.role = 'MEMBER';
  await act(async () => {
    window.dispatchEvent(new Event('pageshow'));
  });
  await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
  expect(previous.value).toBe('');
  expect(document.body.textContent).not.toContain(sample.email);
  expect(writes).toHaveLength(0);
});

function readOnly(
  hash: string,
  reply: (request: Request) => Response | Promise<Response>,
) {
  return setup(hash, sample, undefined, 'ADMIN', true, false, reply);
}
it('取得失敗と0件を区別し、再読込する', async () => {
  let count = 0;
  const { calls } = readOnly(directory, () =>
    ++count === 1
      ? Response.json({}, { status: 503 })
      : Response.json({ ...page, total: 0, items: [] }),
  );
  await screen.findByText(/一時的/);
  click('再読込');
  await screen.findByText(/該当するユーザーはいません/);
  expect(calls).toHaveLength(2);
});
it('範囲外では条件を維持し先頭に戻れる', async () => {
  const { calls } = readOnly(directory, (r) => {
    const n = Number(new URL(r.url).searchParams.get('page'));
    return Response.json(
      n === 1
        ? {
            ...page,
            total: 21,
            items: Array.from({ length: 20 }, (_, i) => ({
              ...row,
              id: id.slice(0, -2) + String(i).padStart(2, '0'),
            })),
          }
        : { ...page, items: [], page: 2 },
    );
  });
  await screen.findByText(/全21件/);
  click('次へ');
  await screen.findByText(/範囲外/);
  click('最初のページへ');
  await screen.findByText(/全21件/);
  expect(calls.map((c) => new URL(c.url).searchParams.get('page'))).toEqual([
    '1',
    '2',
    '1',
  ]);
});
it('検索要求が逆順に完了しても前の一覧を再表示しない', async () => {
  let finish!: (r: Response) => void;
  const a = new Promise<Response>((resolve) => {
    finish = resolve;
  });
  let count = 0;
  const { calls } = readOnly(directory, () =>
    ++count === 1 ? a : Response.json({ ...page, total: 0, items: [] }),
  );
  await waitFor(() => expect(calls).toHaveLength(1));
  change('q', 'unknown');
  click('検索');
  await screen.findByText(/該当するユーザーはいません/);
  await act(async () => finish(Response.json(page)));
  expect(calls[0]?.signal.aborted).toBe(true);
  expect(screen.queryByText(sample.display_name)).toBeNull();
});
it('対象違いを表示せず再読込可能', async () => {
  let count = 0;
  readOnly(path, () =>
    Response.json(++count === 1 ? { ...sample, id: other } : sample),
  );
  await screen.findByRole('alert');
  expect(screen.queryByText(sample.email)).toBeNull();
  click('再読込');
  await screen.findByText('ユーザー詳細');
});
it('認証失効で管理情報を破棄しログインに戻る', async () => {
  readOnly(path, () => Response.json({}, { status: 401 }));
  await screen.findByRole('button', { name: 'ログイン' });
  expect(screen.queryByRole('link', { name: 'ユーザー管理' })).toBeNull();
});
it('権限不足時は再認証確認する。管理照会をループさせない', async () => {
  const { calls } = readOnly(path, () => Response.json({}, { status: 403 }));
  await waitFor(() =>
    expect(screen.queryByRole('link', { name: 'ユーザー管理' })).toBeNull(),
  );
  await screen.findByRole('alert');
  expect(calls).toHaveLength(1);
});
it('操作直前の権限変更を検出し送らない', async () => {
  const { actor, writes } = setup();
  await screen.findByText('パスワード再設定');
  click('パスワード再設定');
  fill();
  actor.user.role = 'MEMBER';
  click('パスワード再設定を確定');
  await screen.findByRole('alert');
  expect(writes).toHaveLength(0);
  expect(document.body.textContent).not.toContain(sample.email);
});
it('変更強制中の一般利用者は昇格操作ができない', async () => {
  setup(path, { ...sample, must_change_password: true });
  await screen.findByText('ユーザー詳細');
  expect(screen.queryByRole('button', { name: 'ロール変更' })).toBeNull();
});
it('通常の無効化で不要な確認フラグを付けない', async () => {
  const { writes } = setup(path, sample, () =>
    Response.json({ code: 'ACTIVE_LOANS' }, { status: 409 }),
  );
  await screen.findByText('無効化');
  click('無効化');
  click('内容を確認');
  click('無効化を確定');
  await screen.findByText(/返却してから/);
  await expectWrite(writes, 'PATCH', target, {
    is_active: false,
    edit_token: sample.edit_token,
  });
});
it('入力拒否で仮値は残さず、サーバー本文を表示しない', async () => {
  const { writes } = setup(path, sample, () =>
    Response.json(
      {
        code: 'VALIDATION_ERROR',
        field_errors: { temporary_password: [secret] },
        message: secret,
      },
      { status: 422 },
    ),
  );
  await screen.findByText('パスワード再設定');
  click('パスワード再設定');
  const el = fill();
  click('パスワード再設定を確定');
  await screen.findByText(/仮パスワードを確認してください/);
  expect(el.value).toBe('');
  expect(document.body.textContent).not.toContain(secret);
  expect(writes).toHaveLength(1);
});
it('登録の応答喪失後に新たな一覧検索だけを行う', async () => {
  const { writes, calls } = setup(directory + '/new', sample, () =>
    Response.json({}, { status: 500 }),
  );
  await screen.findByText('登録');
  change('display_name', sample.display_name);
  change('email', sample.email);
  fill();
  click('登録を確定');
  await screen.findByText(/結果を確認できません/);
  click('登録先メールで検索');
  await screen.findByRole('link', { name: sample.display_name });
  expect(writes).toHaveLength(1);
  expect(new URL(calls[1]!.url).searchParams.get('q')).toBe(sample.email);
  expect(screen.getByText(sample.email)).toBeTruthy();
  expect(calls.map((r) => r.method)).toEqual(['POST', 'GET']);
  expect(location.hash).toBe(directory);
});
it('利用者切替で遅着した詳細を破棄', async () => {
  let resolve!: (r: Response) => void;
  const slow = new Promise<Response>((done) => {
    resolve = done;
  });
  const { actor, calls } = readOnly(path, () => slow);
  await waitFor(() => expect(calls).toHaveLength(1));
  actor.session_epoch = 'c'.repeat(64);
  actor.user.role = 'MEMBER';
  await act(async () => window.dispatchEvent(new Event('pageshow')));
  await screen.findByRole('alert');
  await act(async () => resolve(Response.json(sample)));
  expect(document.body.textContent).not.toContain(sample.email);
});

it('重複するメールアドレスの拒否で仮値を消去し再入力へ戻す', async () => {
  const { writes } = setup(directory + '/new', sample, () =>
    Response.json({ code: 'EMAIL_EXISTS' }, { status: 409 }),
  );
  await screen.findByText('登録');
  change('email', sample.email);
  change('display_name', sample.display_name);
  const pwd = fill();
  click('登録を確定');
  await screen.findByText(/既に登録されています/);
  expect(pwd.value).toBe('');
  expect(button('内容を確認').disabled).toBe(false);
  expect(writes).toHaveLength(1);
});
it('必須の編集情報が欠けたときは詳細と操作を出さない', async () => {
  readOnly(path, () => Response.json({ ...sample, temporary_issue: null }));
  await screen.findByRole('alert');
  expect(screen.queryByRole('button', { name: '無効化' })).toBeNull();
});
it('非表示になったら確認と入力を破棄する', async () => {
  const { writes } = setup();
  await screen.findByText('パスワード再設定');
  click('パスワード再設定');
  const pwd = fill();
  const visibility = vi.spyOn(document, 'hidden', 'get').mockReturnValue(true);
  try {
    fireEvent(document, new Event('visibilitychange'));
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(pwd.value).toBe('');
    expect(writes).toHaveLength(0);
  } finally {
    visibility.mockRestore();
  }
});
it('ロール変更の応答対象が違うと成功扱いしない', async () => {
  const { writes } = setup(path, sample, () =>
    Response.json({ ...sample, role: 'ADMIN', edit_token: token, id: other }),
  );
  await screen.findByText('ロール変更');
  click('ロール変更');
  click('内容を確認');
  click('ロール変更を確定');
  await screen.findByText(/結果を確認できません/);
  expect(location.hash).toBe(path);
  expect(writes).toHaveLength(1);
});
it('確認前の取消では書き込まず詳細へ戻る', async () => {
  const { writes } = setup();
  await screen.findByText('パスワード再設定');
  click('パスワード再設定');
  const el = change('temporary', secret);
  click('キャンセル');
  await screen.findByText('ユーザー詳細');
  expect(el.value).toBe('');
  expect(writes).toHaveLength(0);
});
it('対象変更なしでも古い編集トークンを再利用しない', async () => {
  const { writes } = setup(path, sample, () =>
    Response.json({ ...sample, role: 'ADMIN' }),
  );
  await screen.findByText('ロール変更');
  click('ロール変更');
  click('内容を確認');
  click('ロール変更を確定');
  await screen.findByText(/結果を確認できません/);
  expect(writes).toHaveLength(1);
});
it('登録前に仮値不一致を検出し両方を破棄', async () => {
  const { writes } = setup(directory + '/new');
  await screen.findByText('登録');
  change('email', sample.email);
  change('display_name', sample.display_name);
  const one = change('temporary', secret),
    two = change('repeat', secret.trim());
  click('内容を確認');
  expect(one.value + two.value).toBe('');
  expect(writes).toHaveLength(0);
  expect(screen.getByRole('alert').textContent).toContain('一致');
});
it('発行上限を再送せず最新対象の保守案内へ移る', async () => {
  const { writes } = setup(path, sample, () =>
    Response.json({ code: 'AUTH_VERSION_LIMIT' }, { status: 409 }),
  );
  await screen.findByText('パスワード再設定');
  click('パスワード再設定');
  fill();
  click('パスワード再設定を確定');
  await screen.findByText(/認証版の上限/);
  expect(writes).toHaveLength(1);
  expect(screen.queryByRole('dialog')).toBeNull();
});

const international = 'Example+Demo@BÜCHER.example.com';
const asciiEmail = 'example+demo@xn--bcher-kva.example.com';
it('登録：国際化ドメインの確認・要求・201・詳細を同じASCII表記で照合', async () => {
  const created = { ...sample, email: asciiEmail, must_change_password: true };
  const { writes, calls } = setup(directory + '/new', created, () =>
    Response.json(created, { status: 201 }),
  );
  await screen.findByText('登録');
  change('display_name', sample.display_name);
  change('email', international);
  fill();
  expect(screen.getByRole('dialog').textContent).toContain(asciiEmail);
  expect(writes).toHaveLength(0);
  click('登録を確定');
  await screen.findByText('ユーザー詳細');
  expect(screen.queryByText(/結果を確認できません/)).toBeNull();
  expect(calls.map((c) => c.method)).toEqual(['POST', 'GET']);
  await expectWrite(writes, 'POST', endpoint, {
    display_name: sample.display_name,
    email: asciiEmail,
    role: 'MEMBER',
    initial_password: secret,
  });
});
it.each([asciiEmail, 'else@example.com', 'example+demo@other.example.com'])(
  'メールのみ変更：APIの確定値と違う成功本文を拒否 %s',
  async (reported) => {
    const updated = { ...sample, email: reported, edit_token: token };
    const { writes, replaceDetail, calls } = setup(path + '/edit', sample, () =>
      Response.json(updated),
    );
    await screen.findByText('基本情報の更新');
    change('email', ' ' + international + ' ');
    click('内容を確認');
    expect(screen.getByRole('dialog').textContent).toContain(
      sample.email + ' → ' + asciiEmail,
    );
    replaceDetail(updated);
    click('基本情報の更新を確定');
    if (reported === asciiEmail) await screen.findByText(/が完了しました/);
    else await screen.findByText(/結果を確認できません/);
    await screen.findByText('ユーザー詳細');
    expect(!!screen.queryByText(/が完了しました/)).toBe(
      reported === asciiEmail,
    );
    expect(calls.map((c) => c.method)).toEqual(['GET', 'PATCH', 'GET']);
    await expectWrite(writes, 'PATCH', target, {
      edit_token: sample.edit_token,
      email: asciiEmail,
    });
  },
);
it('正規化後に同一メールなら変更も全端末失効も案内しない', async () => {
  const { writes } = setup(path + '/edit', { ...sample, email: asciiEmail });
  await screen.findByText('基本情報の更新');
  change('email', international);
  click('内容を確認');
  await screen.findByRole('alert');
  expect(screen.queryByRole('dialog')).toBeNull();
  expect(writes).toHaveLength(0);
});
it.each([
  '架空@example.com',
  'unit@bücher.example.com/other',
  'unit@invalid.example.com:80',
  'unit@bücher..example.com',
  'unit@%65xample.com',
  'unit@' + 'あ'.repeat(62) + '.example.com',
])('変換できないアドレスは確認に進めない %s', async (email) => {
  const { writes } = setup(path + '/edit');
  await screen.findByText('基本情報の更新');
  change('email', email);
  click('内容を確認');
  expect(screen.getByRole('alert').textContent).toContain('メールアドレス');
  expect(screen.queryByRole('dialog')).toBeNull();
  expect(writes).toHaveLength(0);
});
it('通常の無効化では一般利用者としての復帰条件だけを示し、取消で送信しない', async () => {
  const { writes } = setup(path, { ...sample, role: 'ADMIN' });
  await screen.findByText('無効化');
  click('無効化');
  click('内容を確認');
  const warning = screen.getByRole('dialog').textContent;
  expect(warning).toContain('一般利用者として復帰');
  expect(warning).not.toContain('再有効化できません');
  expect(warning).not.toContain('終端');
  expect(button('無効化を確定').disabled).toBe(false);
  click('取消');
  expect(writes).toHaveLength(0);
});
it('競合後の最終発行確認は新しい状態で破棄し、再選択時に新しい対象名と版を使う', async () => {
  const { replaceDetail, writes } = setup(path, {
    ...sample,
    temporary_issue: 'last',
    disable_blocks_reactivation: true,
  });
  await screen.findByText('パスワード再設定');
  click('パスワード再設定');
  const pwd = fill();
  fireEvent.click(screen.getByRole('checkbox'));
  replaceDetail({
    ...sample,
    display_name: '再取得した利用者',
    temporary_issue: 'last',
    disable_blocks_reactivation: true,
    edit_token: token,
  });
  click('パスワード再設定を確定');
  await screen.findByText('再取得した利用者');
  expect(pwd.value).toBe('');
  expect(screen.queryByRole('dialog')).toBeNull();
  expect(writes).toHaveLength(1);
  click('パスワード再設定');
  expect(
    document.querySelector<HTMLInputElement>('[name=temporary]')!.value,
  ).toBe('');
  fill();
  expect(screen.getByRole('dialog').textContent).toContain('再取得した利用者');
  expect(screen.getByRole('dialog').textContent).not.toContain(
    sample.display_name,
  );
  expect((screen.getByRole('checkbox') as HTMLInputElement).checked).toBe(
    false,
  );
  expect(button('パスワード再設定を確定').disabled).toBe(true);
  expect(writes).toHaveLength(1);
  fireEvent.click(screen.getByRole('checkbox'));
  click('パスワード再設定を確定');
  await waitFor(() => expect(writes).toHaveLength(2));
  await expectWrite(writes.slice(1), 'POST', target + '/reset-password', {
    edit_token: token,
    temporary_password: secret,
    confirm_last_temporary: true,
  });
  await screen.findByText('ユーザー詳細');
});

it.each(['無効化', '再有効化', 'パスワード再設定'])(
  '通常の%s：専用要求だけで確定し、対象を一度再取得',
  async (action) => {
    const disable = action === '無効化',
      reset = action === 'パスワード再設定';
    const before: Detail = {
      ...sample,
      is_active: action !== '再有効化',
      role: action === '再有効化' ? 'ADMIN' : 'MEMBER',
    };
    const saved: Detail = {
      ...sample,
      is_active: !disable,
      edit_token: token,
      must_change_password: !disable,
    };
    const { writes, calls, replaceDetail } = setup(path, before, () =>
      Response.json(saved, { status: 200 }),
    );
    await screen.findByText(action);
    click(action);
    if (disable) click('内容を確認');
    else fill();
    const dialog = screen.getByRole('dialog');
    if (action === '再有効化') {
      expect(dialog.textContent).toContain('管理者 → 一般利用者');
      expect(button(action + 'を確定').disabled).toBe(true);
      fireEvent.click(screen.getByRole('checkbox'));
    } else expect(screen.queryByRole('checkbox')).toBeNull();
    expect(writes).toHaveLength(0);
    replaceDetail(saved);
    click(action + 'を確定');
    await screen.findByText(action + 'が完了しました。');
    await screen.findByText('ユーザー詳細');
    const method = reset ? 'POST' : 'PATCH';
    const route = reset ? target + '/reset-password' : target;
    expect(calls.map((r) => [r.method, new URL(r.url).pathname])).toEqual([
      ['GET', target],
      [method, route],
      ['GET', target],
    ]);
    await expectWrite(writes, method, route, {
      edit_token: sample.edit_token,
      ...(!disable ? { temporary_password: secret } : {}),
      ...(!reset ? { is_active: !disable } : {}),
    });
  },
);
it('登録で異なるメールの201を受けても詳細へ遷移せず、正規化済みアドレスで照会を案内する', async () => {
  const match: Row = {
    ...row,
    id: other,
    email: asciiEmail,
    display_name: '検索一致担当',
  };
  const { calls, writes } = setup(
    directory + '/new',
    sample,
    () =>
      Response.json({ ...sample, must_change_password: true }, { status: 201 }),
    'ADMIN',
    true,
    false,
    (req) => listPage(new URL(req.url), [row, match]),
  );
  await screen.findByText('登録');
  change('email', international);
  change('display_name', sample.display_name);
  fill();
  click('登録を確定');
  await screen.findByText(/結果を確認できません/);
  expect(location.hash).toBe(directory + '/new');
  expect(calls).toHaveLength(1);
  click('登録先メールで検索');
  const hit = await screen.findByRole('link', { name: match.display_name });
  expect(hit.getAttribute('href')).toBe(directory + '/' + match.id);
  expect(screen.getByText(asciiEmail)).toBeTruthy();
  expect(screen.getByRole('status').textContent).toContain('全1件');
  expect(screen.queryByRole('link', { name: sample.display_name })).toBeNull();
  expect(calls.map((r) => r.method)).toEqual(['POST', 'GET']);
  expect(new URL(calls[1]!.url).searchParams.get('q')).toBe(asciiEmail);
  await expectWrite(writes, 'POST', endpoint, {
    display_name: sample.display_name,
    email: asciiEmail,
    role: 'MEMBER',
    initial_password: secret,
  });
});
