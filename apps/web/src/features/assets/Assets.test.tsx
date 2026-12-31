import { validTimestamp } from '../../api/timestamp';
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from '@testing-library/react';
import { it, expect, afterEach, vi } from 'vitest';
import { AuthPanel } from '../auth/AuthPanel';
import {
  changes,
  validate,
  validVersion,
  strip,
  normalize,
  list,
  parseQuery,
  invalid,
} from './model';

const epoch = 'a'.repeat(64);
const id = 'b511cbab-fb02-478e-bca1-4d9ae762a11e';
const row = {
  id,
  asset_code: 'PC-01',
  name: '貸出用',
  category: 'PC',
  manufacturer: '工房',
  model: null,
  serial_number: null,
  notes: null,
  status: 'ON_LOAN' as const,
  created_at: '2026-12-01T08:00:00Z',
  updated_at: '2026-12-01T08:00:00Z',
  version: 3,
};
const url = list + '/' + id;
const initial = {
  q: undefined,
  category: undefined,
  page: 1,
  page_size: 20,
  status: undefined,
};
const page = { items: [row], page: 1, page_size: 20, total: 22 };
function mount(
  hash: string,
  reply: (r: Request) => Response | Promise<Response>,
  role = 'ADMIN',
  saved: string | null = epoch,
  identityRead?: (index: number) => Response | undefined,
) {
  history.replaceState(saved ? { session_epoch: saved } : null, '', hash);
  const identity = {
    user: {
      id,
      role,
      is_active: true,
      email: 'asset@example.com',
      display_name: '担当者',
    },
    must_change_password: false,
    expires_at: '2030-01-01T00:00:00Z',
    session_epoch: epoch,
  };
  const requests: Request[] = [];
  vi.stubGlobal('navigator', {
    locks: {
      request: (_lock: string, _options: unknown, run: () => unknown) => run(),
    },
  });
  let reads = 0;
  vi.stubGlobal('fetch', async (r: Request) => {
    const path = new URL(r.url).pathname;
    if (path.endsWith('/me')) {
      const override = identityRead?.(++reads);
      if (override) return override;
      return identity.session_epoch === 'expired'
        ? Response.json({}, { status: 401 })
        : Response.json(identity);
    }
    if (path.endsWith('/csrf')) return Response.json({ csrf_token: 'test' });
    requests.push(r);
    return reply(r);
  });
  render(<AuthPanel />);
  return { requests, identity };
}
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  history.replaceState(null, '', '/');
});
const button = (name: string) => screen.getByRole('button', { name });
const input = (name: string) => screen.getByLabelText(name, { exact: true });
const change = (name: string, value: string) =>
  fireEvent.change(input(name), { target: { value } });
async function fill() {
  await screen.findByLabelText('管理番号');
  change('管理番号', ' pc-01 ');
  change('資産名', '貸出用');
  change('カテゴリ', 'PC');
}
it.each(['\u001c', '\u0085', '\ufeff', '\u3000'])(
  'uses Python whitespace for %j',
  (c) => {
    const keep = c === '\ufeff';
    for (const v of [c, c + 'a' + c, 'a' + c + 'b']) {
      const expected = keep || v.startsWith('a') ? v : v === c ? '' : 'a';
      expect(strip(v)).toBe(expected);
      expect(normalize('manufacturer', v)).toBe(expected || null);
      expect(normalize('notes', v)).toBe(expected ? v : null);
      expect(parseQuery(list + '?q=' + encodeURIComponent(v))?.q).toBe(
        expected || undefined,
      );
      const { errors, data } = validate({
        asset_code: v,
        name: v,
        category: v,
        notes: '',
        model: '',
        manufacturer: '',
        serial_number: '',
      });
      expect(!!errors.asset_code).toBe(expected !== 'a');
      expect(!!errors.name).toBe(!expected);
      if (expected === 'a') expect(data.asset_code).toBe('A');
    }
  },
);
it('handles unicode boundaries and sends changed fields only', () => {
  const values = {
    asset_code: 'pc-01',
    name: '😀'.repeat(120),
    category: 'PC',
    manufacturer: ' ',
    serial_number: '',
    model: '',
    notes: ' A\r\nB\r ',
  };
  const { data, errors } = validate(values);
  expect(errors).toEqual({});
  expect(changes(data, row)).toEqual({
    version: 3,
    name: values.name,
    manufacturer: null,
    notes: ' A\nB\n ',
  });
  for (const asset_code of ['Ａ', 'ß', 'A A', 'ı'])
    expect(validate({ ...values, asset_code }).errors.asset_code).toBeTruthy();
  for (const v of ['\0', '\ud800', '\udfff', 'e\u0301'.repeat(61)])
    expect(invalid(v, 120)).toBe(true);
  for (const v of [1, Number.MAX_SAFE_INTEGER])
    expect(validVersion(v)).toBe(true);
  for (const v of [0, -1, 1.1, NaN, '1', Number.MAX_SAFE_INTEGER + 1])
    expect(validVersion(v)).toBe(false);
  for (const q of [
    'page=0',
    'page_size=101',
    'page=1&page=2',
    'q=x&role=1',
    'status=bad',
  ])
    expect(parseQuery(list + '?' + q)).toBeUndefined();
  expect(parseQuery(list)).toEqual(initial);
});
it('searches and moves pages without sending session state', async () => {
  const { requests } = mount(list, () => Response.json(page));
  await screen.findByText(row.name);
  expect(document.activeElement?.textContent).toBe('資産一覧');
  fireEvent.change(screen.getByRole('searchbox'), {
    target: { value: ' pc ' },
  });
  fireEvent.click(button('検索'));
  await waitFor(() => expect(requests.length).toBe(2));
  await screen.findByText(row.name);
  fireEvent.click(button('次へ'));
  await waitFor(() => expect(requests.length).toBe(3));
  expect(new URL(requests[2]!.url).searchParams.get('page')).toBe('2');
  expect(new URL(requests[2]!.url).searchParams.get('q')).toBe('pc');
  expect(location.hash).not.toContain(epoch);
  expect(requests.every((r) => !r.url.includes(epoch))).toBe(true);
});
it.each([null, 'b'.repeat(64), 'bad'])(
  'rejects unverified history %s',
  async (saved) => {
    const { requests } = mount(
      list + '?q=private&page=3',
      () => Response.json({ ...page, total: 0, items: [] }),
      'MEMBER',
      saved,
    );
    await screen.findByText('資産はまだ登録されていません。');
    expect(screen.queryByText(/資産登録/)).toBeNull();
    expect(location.hash).toBe(list);
    expect(requests[0]?.url).not.toContain('private');
  },
);
it.each([list + '/new', url + '/edit'])(
  'blocks MEMBER writes on %s',
  async (hash) => {
    const { requests } = mount(hash, () => Response.json(row), 'MEMBER');
    await screen.findByText('この操作は許可されていません。');
    expect(requests).toHaveLength(0);
  },
);
it('holds requests when the API epoch is missing', async () => {
  const { requests, identity } = mount(list + '?q=old', () =>
    Response.json(page),
  );
  identity.session_epoch = '';
  await screen.findByText('再試行');
  expect(requests).toHaveLength(0);
  expect(location.hash).toBe(list);
});
it('discards a late response after a user change', async () => {
  let complete!: (r: Response) => void;
  const { requests, identity } = mount(
    list + '?q=old',
    () =>
      new Promise<Response>((done) => {
        complete = done;
      }),
  );
  await waitFor(() => expect(requests).toHaveLength(1));
  identity.session_epoch = 'expired';
  fireEvent(window, new Event('pageshow'));
  await screen.findByRole('heading', { name: 'ログイン' });
  expect(requests[0]?.signal.aborted).toBe(true);
  await act(async () => complete(Response.json(page)));
  expect(screen.queryByText(row.name)).toBeNull();
});
it('links local and server field errors and prevents double submission', async () => {
  const { requests } = mount(list + '/new', () =>
    Response.json(
      { code: 'VALIDATION_ERROR', field_errors: { name: ['資産名のエラー'] } },
      { status: 422 },
    ),
  );
  await screen.findByText('保存');
  fireEvent.click(button('保存'));
  expect(document.activeElement).toBe(input('管理番号'));
  await fill();
  const form = button('保存').closest('form')!;
  fireEvent.submit(form);
  fireEvent.submit(form);
  const error = await screen.findByText('資産名のエラー');
  expect(document.activeElement).toBe(input('資産名'));
  expect(input('資産名').getAttribute('aria-describedby')).toContain(error.id);
  expect(requests).toHaveLength(1);
  expect((await requests[0]!.json()).asset_code).toBe('PC-01');
});
it('requires explicit re-edit and uses latest untouched fields', async () => {
  let reads = 0,
    writes = 0;
  const { requests } = mount(url + '/edit', (r) => {
    if (r.method === 'PATCH')
      return ++writes === 1
        ? Response.json({ code: 'ASSET_VERSION_CONFLICT' }, { status: 409 })
        : Response.json(row);
    return Response.json(
      ++reads === 1 ? row : { ...row, category: '新分類', version: 4 },
    );
  });
  await screen.findByDisplayValue(row.name);
  change('資産名', '訂正');
  fireEvent.click(button('保存'));
  fireEvent.click(await screen.findByText('最新の内容を取得'));
  await screen.findByText('最新の版を基に再編集');
  expect((button('保存') as HTMLButtonElement).disabled).toBe(true);
  fireEvent.click(button('最新の版を基に再編集'));
  expect((input('カテゴリ') as HTMLInputElement).value).toBe('新分類');
  fireEvent.click(button('保存'));
  await waitFor(() => expect(writes).toBe(2));
  expect(await requests.filter((r) => r.method === 'PATCH')[1]?.json()).toEqual(
    { version: 4, name: '訂正' },
  );
});
it.each([409, 503, 0])(
  'distinguishes duplicate and uncertain saves %i',
  async (status) => {
    const { requests } = mount(list + '/new', () => {
      if (!status) throw new Error();
      return Response.json(
        { code: status === 409 ? 'ASSET_CODE_EXISTS' : 'SERVICE_UNAVAILABLE' },
        { status },
      );
    });
    await fill();
    fireEvent.click(button('保存'));
    await screen.findByText(
      status === 409 ? 'この管理番号は登録済みです。' : '管理番号で検索',
    );
    expect(requests).toHaveLength(1);
  },
);
it.each([403, 404, 503])('notifies on detail error %i', async (status) => {
  mount(url, () => Response.json({}, { status }));
  await screen.findByRole('alert');
  expect(screen.queryByText('編集')).toBeNull();
});
it('rejects unsafe versions before edit', async () => {
  mount(url + '/edit', () => Response.json({ ...row, version: 2 ** 53 }));
  await screen.findByText(/版または識別/);
  expect(screen.queryByText('保存')).toBeNull();
});

it('does not replay a rejected request when identity still appears valid', async () => {
  const { requests } = mount(list + '?q=old', () =>
    Response.json({}, { status: 401 }),
  );
  await screen.findByText('再試行');
  expect(requests).toHaveLength(1);
  expect(location.hash).toBe(list);
});
it('withholds requests on session switch between identity reads', async () => {
  const { requests, identity } = mount(list + '?q=old', () =>
    Response.json(page),
  );
  let reads = 0;
  Object.defineProperty(identity, 'session_epoch', {
    enumerable: true,
    get: () => (++reads === 1 ? epoch : 'b'.repeat(64)),
  });
  await screen.findByText('再試行');
  expect(requests).toHaveLength(0);
});
it.each([403, 404, 409, 503])(
  'prevents repeat edits after status %i',
  async (status) => {
    const { requests } = mount(url + '/edit', (r) =>
      r.method === 'GET'
        ? Response.json(row)
        : Response.json(
            { code: status === 409 ? 'ASSET_VERSION_LIMIT' : 'ERROR' },
            { status },
          ),
    );
    await screen.findByDisplayValue(row.name);
    change('資産名', '訂正');
    fireEvent.click(button('保存'));
    await screen.findByText(
      status === 409
        ? /管理者に連絡/
        : status === 403
          ? /許可されていません/
          : status === 404
            ? /見つかりません/
            : /詳細を再取得して/,
    );
    expect((button('保存') as HTMLButtonElement).disabled).toBe(true);
    expect(requests).toHaveLength(2);
  },
);

it('recovers from a list network failure and an out-of-range page', async () => {
  const { requests } = mount(list + '?page=3&q=PC', (r) => {
    if (requests.length === 1) throw new Error();
    return Response.json(
      new URL(r.url).searchParams.get('page') === '3'
        ? { ...page, items: [], page: 3 }
        : page,
    );
  });
  fireEvent.click(await screen.findByText('再試行'));
  fireEvent.click(await screen.findByText('先頭ページへ'));
  await screen.findByText(row.name);
  expect(new URL(requests[2]!.url).searchParams.get('q')).toBe('PC');
});
it('drops an unsaved draft after re-login before sending', async () => {
  const { requests, identity } = mount(list + '/new', () =>
    Response.json(page),
  );
  await fill();
  identity.session_epoch = 'd'.repeat(64);
  fireEvent.click(button('保存'));
  await screen.findByText(row.name);
  expect(requests.map((r) => r.method)).toEqual(['GET']);
  expect(screen.queryByText('保存')).toBeNull();
});
it('rejects unsafe versions before opening an editor', async () => {
  const { requests } = mount(url + '/edit', () =>
    Response.json({ ...row, version: Number.MAX_SAFE_INTEGER + 1 }),
  );
  await screen.findByText(/版または識別情報/);
  expect(screen.queryByText('保存')).toBeNull();
  expect(requests).toHaveLength(1);
});
it.each(['AVAILABLE', 'ON_LOAN', 'RETIRED', 'MAINTENANCE'])(
  'edits basic information for %s',
  async (status) => {
    mount(url + '/edit', () => Response.json({ ...row, status }));
    await screen.findByDisplayValue(row.name);
    expect((input('管理番号') as HTMLInputElement).readOnly).toBe(true);
    expect((input('資産名') as HTMLInputElement).disabled).toBe(false);
    expect(screen.queryByRole('combobox')).toBeNull();
  },
);

it.each([401, 503, 0])(
  'classifies final me failure %i before restoration',
  async (status) => {
    const { requests } = mount(
      list + '?q=old',
      () => Response.json(page),
      'ADMIN',
      epoch,
      (n) => {
        if (n !== 2) return;
        if (!status) throw new TypeError('offline');
        return Response.json({}, { status });
      },
    );
    if (status === 401) {
      await screen.findByRole('heading', { name: 'ログイン' });
      expect(screen.queryByText('再試行')).toBeNull();
    } else {
      await screen.findByText('再試行');
      expect(screen.queryByRole('heading', { name: 'ログイン' })).toBeNull();
    }
    expect(requests).toHaveLength(0);
    expect(location.hash).toBe(list);
  },
);
it('stops at the last identity read before asset dispatch on 401', async () => {
  const { requests } = mount(
    list,
    () => Response.json(page),
    'ADMIN',
    epoch,
    (n) => (n === 4 ? Response.json({}, { status: 401 }) : undefined),
  );
  await screen.findByRole('heading', { name: 'ログイン' });
  expect(requests).toHaveLength(0);
});
it('distinguishes unset values from literal markers on both sides', async () => {
  let reads = 0;
  mount(url + '/edit', (r) =>
    r.method === 'PATCH'
      ? Response.json({ code: 'ASSET_VERSION_CONFLICT' }, { status: 409 })
      : Response.json(
          ++reads === 1
            ? row
            : {
                ...row,
                version: 4,
                model: '—',
                manufacturer: null,
                notes: '未設定',
              },
        ),
  );
  await screen.findByDisplayValue(row.name);
  change('メーカー', '—');
  change('型番', '　');
  fireEvent.click(button('保存'));
  fireEvent.click(await screen.findByText('最新の内容を取得'));
  await screen.findByText('最新の版を基に再編集');
  const cells = (label: string) =>
    Array.from(
      screen
        .getByRole('rowheader', { name: label })
        .parentElement!.querySelectorAll('td'),
      (c) => c.textContent,
    );
  expect(cells('メーカー')).toEqual(['「—」', '未設定']);
  expect(cells('型番')).toEqual(['未設定', '「—」']);
  expect(cells('備考')).toEqual(['未設定', '「未設定」']);
  expect((input('型番') as HTMLInputElement).value).toBe('　');
});

const overview = '#/dashboard';
const summary = {
  total: 10,
  by_status: { AVAILABLE: 1, ON_LOAN: 2, MAINTENANCE: 3, RETIRED: 4 },
};
it.each(['ADMIN', 'MEMBER'])(
  'opens dashboard for %s and shows all counts',
  async (role) => {
    const { requests } = mount('/', () => Response.json(summary), role, null);
    await screen.findByText('状態別の内訳');
    expect(location.hash).toBe(overview);
    expect(new URL(requests[0]!.url).pathname).toBe('/api/v1/dashboard');
    expect(requests[0]!.cache).toBe('no-store');
    expect(
      screen.getByRole('region', { name: '資産の集計' }).textContent,
    ).toMatch(
      /資産総数10件.*利用可能1件.*貸出中2件.*メンテナンス中3件.*廃棄・除籍済み4件/,
    );
  },
);
it.each([
  ['資産総数', ''],
  ['利用可能', 'AVAILABLE'],
  ['貸出中', 'ON_LOAN'],
  ['メンテナンス中', 'MAINTENANCE'],
  ['廃棄・除籍済み', 'RETIRED'],
])('starts a clean query for %s', async (label, status) => {
  const { requests } = mount(overview, (r) =>
    Response.json(r.url.endsWith('/dashboard') ? summary : page),
  );
  fireEvent.click(
    await screen.findByRole('button', { name: new RegExp(label) }),
  );
  await screen.findByText(row.name);
  expect(Object.fromEntries(new URL(requests[1]!.url).searchParams)).toEqual({
    page: '1',
    page_size: '20',
    ...(status ? { status } : {}),
  });
  expect(history.state.session_epoch).toBe(epoch);
});
it.each([503, 0])(
  'retries dashboard after failure %i without displaying a false zero',
  async (status) => {
    let calls = 0;
    mount(overview, () => {
      if (++calls === 1) {
        if (!status) throw new Error();
        return Response.json({}, { status });
      }
      return Response.json({
        total: 0,
        by_status: { AVAILABLE: 0, ON_LOAN: 0, MAINTENANCE: 0, RETIRED: 0 },
      });
    });
    const retry = await screen.findByText('再試行');
    expect(screen.queryByText('資産総数')).toBeNull();
    fireEvent.click(retry);
    await screen.findByText('資産はまだ登録されていません。');
    expect(calls).toBe(2);
  },
);
it('drops a delayed dashboard after session replacement', async () => {
  let finish!: (r: Response) => void;
  const { requests, identity } = mount(overview, (r) =>
    r.url.endsWith('/dashboard')
      ? new Promise<Response>((done) => {
          finish = done;
        })
      : Response.json(page),
  );
  await screen.findByText('資産件数を読み込んでいます…');
  await waitFor(() => expect(requests).toHaveLength(1));
  identity.session_epoch = 'b'.repeat(64);
  identity.user.id = '27e292ba-85ef-40a4-a43c-a843ab3cc605';
  identity.user.role = 'MEMBER';
  fireEvent(window, new Event('pageshow'));
  await screen.findByText(row.name);
  expect(requests[0]!.signal.aborted).toBe(true);
  await act(async () => finish(Response.json(summary)));
  expect(screen.queryByText('資産総数')).toBeNull();
});
it('clears a dashboard on session expiry', async () => {
  const { identity, requests } = mount(overview, () => Response.json(summary));
  await screen.findByText('資産総数');
  identity.session_epoch = 'expired';
  fireEvent(window, new Event('pageshow'));
  await screen.findByRole('heading', { name: 'ログイン' });
  expect(screen.queryByText('資産総数')).toBeNull();
  expect(requests).toHaveLength(1);
});

const available = { ...row, status: 'AVAILABLE', current_loan: null };
const candidate = {
  id: 'ad37ce31-0e75-4210-9136-69c0872cdd15',
  display_name: '候補A',
};
const loanEntry = {
  id,
  asset: row,
  borrower: candidate,
  checked_out_at: row.created_at,
  returned_at: null,
};
const loanPage = { page: 1, page_size: 1, total: 1, items: [loanEntry] };
it.each([
  ['AVAILABLE', false, ['自分に貸し出す']],
  ['ON_LOAN', true, ['返却']],
  ['ON_LOAN', false, []],
  ['MAINTENANCE', false, []],
  ['RETIRED', false, []],
] as const)('member permissions %s own=%s', async (status, mine, expected) => {
  const { requests } = mount(
    url,
    () =>
      Response.json({
        ...row,
        status,
        current_loan: status === 'ON_LOAN' ? { is_mine: mine } : null,
      }),
    'MEMBER',
  );
  await screen.findByText('貸出・状態管理');
  expect(
    Array.from(
      document.querySelectorAll('.movement button'),
      (b) => b.textContent,
    ),
  ).toEqual(expected);
  expect(screen.queryByText('編集')).toBeNull();
  expect(requests).toHaveLength(1);
});
it.each([Number.MAX_SAFE_INTEGER - 1, Number.MAX_SAFE_INTEGER])(
  'reserves the last version %i',
  async (version) => {
    mount(url, () => Response.json({ ...available, version }));
    await screen.findByText(/終了用の版予約/);
    for (const op of ['貸出', 'メンテナンス開始'])
      expect((button(op) as HTMLButtonElement).disabled).toBe(true);
    expect((button('除籍') as HTMLButtonElement).disabled).toBe(
      version === Number.MAX_SAFE_INTEGER,
    );
  },
);
it('uses the reserved version for return', async () => {
  const version = Number.MAX_SAFE_INTEGER - 1;
  const { requests } = mount(
    url,
    (r) =>
      r.method === 'POST'
        ? Response.json({ ...available, version: version + 1 })
        : Response.json({ ...row, version, current_loan: { is_mine: true } }),
    'MEMBER',
  );
  fireEvent.click(await screen.findByText('返却'));
  fireEvent.click(button('返却を確定'));
  await screen.findByText('返却が完了しました。');
  expect(await requests[1]!.json()).toEqual({ version });
});
it.each(['network', 'broken', '503', 'invalid'])(
  'checks detail and history once on uncertain checkout: %s',
  async (fault) => {
    const { requests } = mount(
      url,
      (r) => {
        if (r.method === 'POST') {
          if (fault === 'network') throw Error();
          if (fault === 'broken') return new Response('{');
          if (fault === 'invalid') return Response.json(available);
          return Response.json({ request_id: id }, { status: 503 });
        }
        return Response.json(
          r.url.includes('/loans')
            ? { ...loanPage, total: 0, items: [] }
            : available,
        );
      },
      'MEMBER',
    );
    fireEvent.click(await screen.findByText('自分に貸し出す'));
    const submit = button('貸出を確定');
    fireEvent.click(submit);
    fireEvent.click(submit);
    await screen.findByText(/結果を確認できません/);
    await screen.findByText('貸出履歴はありません。');
    await screen.findByText('貸出・状態管理');
    expect(requests.filter((r) => r.method === 'POST')).toHaveLength(1);
    expect(await requests[1]!.json()).toEqual({ version: 3 });
    expect(requests.filter((r) => r.url.endsWith(id))).toHaveLength(2);
    expect(requests.some((r) => r.url.includes('/borrowers'))).toBe(false);
    if (fault === '503')
      expect(screen.getByRole('alert').textContent).toContain(id);
  },
);
it('does not repeat a rejected selection and discards candidates on re-login', async () => {
  const { requests, identity } = mount(url, (r) =>
    r.method === 'POST'
      ? Response.json({ code: 'CONFLICT' }, { status: 409 })
      : Response.json(
          r.url.includes('/borrowers')
            ? { ...loanPage, items: [candidate] }
            : new URL(r.url).pathname.endsWith('/assets')
              ? page
              : available,
        ),
  );
  fireEvent.click(await screen.findByText('貸出'));
  fireEvent.change(screen.getByLabelText('表示名'), {
    target: { value: '候補A' },
  });
  fireEvent.click(button('候補を検索'));
  fireEvent.click(await screen.findByText(candidate.id));
  fireEvent.click(button('貸出を確定'));
  await screen.findByText(/選び直して/);
  fireEvent.click(await screen.findByText(candidate.id));
  expect(screen.queryByText('候補を検索')).toBeNull();
  identity.session_epoch = 'b'.repeat(64);
  fireEvent.click(button('貸出を確定'));
  await screen.findByRole('link', { name: row.name });
  expect(screen.queryByText(candidate.id)).toBeNull();
  expect(requests.filter((r) => r.method === 'POST')).toHaveLength(1);
  expect(requests.filter((r) => r.url.includes('q='))).toHaveLength(1);
  expect(JSON.stringify(history.state)).not.toContain(candidate.display_name);
});
it('restores only history paging and recovers an out-of-range page', async () => {
  const { requests } = mount('#/loans?page=3&page_size=1', (r) =>
    Response.json(
      r.url.includes('page=3') ? { ...loanPage, page: 3, items: [] } : loanPage,
    ),
  );
  fireEvent.click(await screen.findByText('先頭ページへ'));
  await screen.findByText(candidate.id);
  expect(location.hash).toBe('#/loans?page=1&page_size=1');
  expect(requests).toHaveLength(2);
});
it.each(['q=private', 'page=0', 'page=1&page=2', 'page_size=101'])(
  'rejects invalid history state %s',
  async (query) => {
    const { requests } = mount('#/loans?' + query, () =>
      Response.json(loanPage),
    );
    await screen.findByText(candidate.id);
    expect(location.hash).toBe('#/loans');
    expect(new URL(requests[0]!.url).search).toBe('?page=1&page_size=20');
  },
);
it.each([403, 503, 401])('handles loan read status %i', async (status) => {
  const { identity } = mount('#/loans', () => {
    if (status === 401) identity.session_epoch = 'expired';
    return Response.json({}, { status });
  });
  if (status === 401) await screen.findByRole('heading', { name: 'ログイン' });
  else
    await screen.findByText(
      status === 403 ? /許可されていません/ : /一時的に利用できません/,
    );
});
it.each(['history', 'candidates', 'write'])(
  'discards late %s after role switch',
  async (kind) => {
    let finish!: (r: Response) => void;
    const { identity, requests } = mount(
      kind === 'history' ? '#/loans' : url,
      (r) => {
        if (new URL(r.url).pathname.endsWith('/assets'))
          return Response.json(page);
        if (r.method === 'GET' && r.url.endsWith(id))
          return Response.json(available);
        return new Promise<Response>((resolve) => {
          finish = resolve;
        });
      },
    );
    if (kind === 'candidates') fireEvent.click(await screen.findByText('貸出'));
    if (kind === 'write') {
      fireEvent.click(await screen.findByText('除籍'));
      fireEvent.click(button('除籍を確定'));
    }
    await waitFor(() => expect(finish).toBeDefined());
    const pending = requests.at(-1)!;
    identity.session_epoch = 'd'.repeat(64);
    identity.user.role = 'MEMBER';
    identity.user.id = '27e292ba-85ef-40a4-a43c-a843ab3cc605';
    fireEvent(window, new Event('pageshow'));
    await screen.findByText(row.name);
    expect(pending.signal.aborted).toBe(true);
    await act(async () =>
      finish(
        Response.json(
          kind === 'history'
            ? loanPage
            : kind === 'write'
              ? { ...row, status: 'RETIRED', version: 4 }
              : { ...loanPage, items: [candidate] },
        ),
      ),
    );
    expect(screen.queryByText(candidate.id)).toBeNull();
    expect(screen.queryByText(/完了しました/)).toBeNull();
  },
);
it('rejects a malformed response with its safe investigation ID and no retry', async () => {
  const { requests } = mount(url, (r) =>
    r.method === 'POST'
      ? new Response('{', { headers: { 'x-request-id': id } })
      : Response.json(available),
  );
  fireEvent.click(await screen.findByText('除籍'));
  fireEvent.click(button('除籍を確定'));
  await screen.findByText(/結果を確認できません/);
  expect(screen.getByRole('alert').textContent).toContain(id);
  expect(requests.map((r) => r.method)).toEqual(['GET', 'POST', 'GET']);
});
it('discards a forbidden history projection for a member', async () => {
  mount('#/loans', () => Response.json(loanPage), 'MEMBER');
  await screen.findByText(/表示範囲を確認できません/);
  expect(screen.queryByText(candidate.id)).toBeNull();
  expect(screen.queryByText(candidate.display_name)).toBeNull();
});
it('abandons checkout after a competing retirement without fetching candidates again', async () => {
  let retired = false;
  const { requests } = mount(url, (r) => {
    if (r.method === 'POST') {
      retired = true;
      return Response.json({ code: 'ASSET_VERSION_CONFLICT' }, { status: 409 });
    }
    return Response.json(
      r.url.includes('borrowers')
        ? { ...loanPage, items: [candidate] }
        : retired
          ? { ...available, status: 'RETIRED', version: 4 }
          : available,
    );
  });
  fireEvent.click(await screen.findByText('貸出'));
  fireEvent.click(await screen.findByText(candidate.id));
  fireEvent.click(button('貸出を確定'));
  await screen.findByText('廃棄・除籍済み');
  expect(screen.queryByText(candidate.id)).toBeNull();
  expect(requests.filter((r) => r.url.includes('borrowers'))).toHaveLength(1);
  expect(screen.getByText('編集')).toBeTruthy();
});
it('drops a late search result and accepts only the selected UUID', async () => {
  let release!: (r: Response) => void;
  const { requests } = mount(url, (r) => {
    if (r.url.includes('q=old'))
      return new Promise<Response>((resolve) => {
        release = resolve;
      });
    if (r.url.includes('/borrowers'))
      return Response.json({ ...loanPage, items: [candidate] });
    if (r.method === 'POST') return Response.json({ ...row, version: 4 });
    return Response.json(available);
  });
  fireEvent.click(await screen.findByText('貸出'));
  await screen.findByText(candidate.id);
  change('表示名', 'old');
  fireEvent.click(button('候補を検索'));
  await waitFor(() => expect(release).toBeDefined());
  change('表示名', 'new');
  fireEvent.click(button('候補を検索'));
  await screen.findByText(candidate.id);
  await act(async () =>
    release(Response.json({ ...loanPage, items: [{ ...candidate, id }] })),
  );
  expect(screen.queryByText(id)).toBeNull();
  fireEvent.click(screen.getByText(candidate.id));
  fireEvent.click(button('貸出を確定'));
  await screen.findByText('貸出が完了しました。');
  expect(await requests.find((r) => r.method === 'POST')!.json()).toEqual({
    version: 3,
    borrower_id: candidate.id,
  });
});

it('checks calendar, zone, clock and fractional seconds without normalization', () => {
  for (const value of [
    '2028-02-29T10:00:00Z',
    '2000-02-29T23:59:59.1+09:00',
    '2026-12-01T10:00:00Z',
    '2026-12-01T10:00:00.123456Z',
    '2026-12-01t10:00:00.123456789z',
    '2026-01-01T00:00:00-03:30',
    '2026-12-01T10:00:00+00:00',
  ]) {
    expect(validTimestamp(value), value).toBe(true);
  }
  for (const value of [
    undefined,
    null,
    42,
    {},
    true,
    '',
    '2026-02-30T10:00:00Z',
    '2026-02-29T10:00:00Z',
    '1900-02-29T10:00:00Z',
    '2026-04-31T10:00:00Z',
    '0000-01-01T00:00:00Z',
    '2026-12-01T10:00:00',
    '2026-12-01 10:00:00Z',
    '2026-12-01T10:00:00Z\n',
    ...['00-10', '13-10', '01-00', '01-32', '06-31', '09-31', '11-31'].map(
      (md) => '2026-' + md + 'T10:00:00Z',
    ),
    ...[
      '24:00:00Z',
      '10:60:00Z',
      '10:00:60Z',
      '10:00Z',
      '10:00:00.Z',
      '10:00:00,1Z',
      '10:00:00+24:00',
      '10:00:00-08:60',
      '10:00:00+0900',
      '10:00:00+9:00',
      '10:00:00Zextra',
    ].map((t) => '2026-12-01T' + t),
  ]) {
    expect(validTimestamp(value), String(value)).toBe(false);
  }
});

it.each(['503', 'json', 'id', 'calendar', 'zone', 'missing', 'null', 'type'])(
  'rechecks each uncertain checkout and return (%s)',
  async (fault) => {
    let posts = 0,
      reads = 0;
    const { requests } = mount(
      url,
      (r) => {
        if (r.method === 'POST') {
          posts++;
          if (fault === '503') return Response.json({}, { status: 503 });
          if (fault === 'json') return new Response('{');
          const times: Record<string, unknown> = {
            calendar: '2026-02-30T10:00:00Z',
            zone: '2026-12-01T10:00:00',
            missing: undefined,
            null: null,
            type: 123,
            id: row.updated_at,
          };
          return Response.json({
            id: fault === 'id' ? candidate.id : id,
            status: posts === 1 ? 'ON_LOAN' : 'AVAILABLE',
            version: 3 + posts,
            updated_at: times[fault],
          });
        }
        if (r.url.includes('/loans')) {
          reads++;
          return Response.json({
            ...loanPage,
            total: reads === 1 ? 7 : 1,
            items: [
              {
                ...loanEntry,
                borrower: 'SELF',
                returned_at: reads === 1 ? null : row.updated_at,
              },
            ],
          });
        }
        return Response.json(
          posts === 1
            ? { ...row, version: 4, current_loan: { is_mine: true } }
            : { ...available, version: 3 + posts },
        );
      },
      'MEMBER',
    );
    fireEvent.click(await screen.findByText('自分に貸し出す'));
    fireEvent.click(button('貸出を確定'));
    await screen.findByText(/全 7 件/);
    expect(screen.getByRole('article').textContent).toContain('貸出中');
    expect(screen.getByRole('alert').textContent).toContain(
      '結果を確認できません',
    );
    fireEvent.click(button('返却'));
    fireEvent.click(button('返却を確定'));
    await screen.findByText('返却済み');
    await screen.findByText('自分に貸し出す');
    expect(screen.queryByText(/全 7 件/)).toBeNull();
    expect(screen.queryByText(/完了しました/)).toBeNull();
    expect(screen.getByRole('alert').textContent).toContain(
      '結果を確認できません',
    );
    expect(requests.filter((r) => r.url.endsWith(id))).toHaveLength(3);
    expect(
      requests
        .filter((r) => r.method === 'POST')
        .map((r) => new URL(r.url).pathname.split('/').pop()),
    ).toEqual(['checkout', 'return']);
    expect(reads).toBe(2);
  },
);

it.each(['late', 'error'])(
  'drops the first history %s before the second read finishes',
  async (mode) => {
    let posts = 0,
      reads = 0;
    const old = deferredHistory(),
      latest = deferredHistory();
    const { requests } = mount(
      url,
      (r) => {
        if (r.method === 'POST') {
          posts++;
          return Response.json({}, { status: 503 });
        }
        if (r.url.includes('/loans')) {
          reads++;
          if (reads === 2) return latest.promise;
          return mode === 'late'
            ? old.promise
            : Response.json({}, { status: 403 });
        }
        return Response.json(
          posts === 1
            ? { ...row, version: 4, current_loan: { is_mine: true } }
            : { ...available, version: 3 + posts },
        );
      },
      'MEMBER',
    );
    fireEvent.click(await screen.findByText('自分に貸し出す'));
    fireEvent.click(button('貸出を確定'));
    await waitFor(() => expect(reads).toBe(1));
    if (mode === 'error') await screen.findByText(/許可されていません/);
    fireEvent.click(await screen.findByText('返却'));
    fireEvent.click(button('返却を確定'));
    await waitFor(() => expect(reads).toBe(2));
    expect(screen.queryByText(/許可されていません/)).toBeNull();
    expect(screen.getByText(/履歴を読み込んでいます/)).toBeTruthy();
    if (mode === 'late')
      expect(
        requests.find((r) => r.url.includes('/loans'))!.signal.aborted,
      ).toBe(true);
    await act(async () =>
      latest.resolve(Response.json({ ...loanPage, items: [], total: 0 })),
    );
    await screen.findByText('貸出履歴はありません。');
    await act(async () =>
      old.resolve(
        Response.json({
          ...loanPage,
          items: [{ ...loanEntry, borrower: 'SELF' }],
        }),
      ),
    );
    expect(screen.queryByRole('article')).toBeNull();
    expect(screen.getByText('貸出履歴はありません。')).toBeTruthy();
  },
);
function deferredHistory() {
  let resolve!: (response: Response) => void;
  const promise = new Promise<Response>((done) => {
    resolve = done;
  });
  return { promise, resolve };
}

it('drops the business screen on a change-only rejection and does not retry its read', async () => {
  let restricted = false;
  const { requests, identity } = mount(
    url,
    () => {
      restricted = true;
      return Response.json(
        { code: 'PASSWORD_CHANGE_REQUIRED' },
        { status: 403 },
      );
    },
    'ADMIN',
    epoch,
    () =>
      restricted
        ? Response.json({ ...identity, must_change_password: true })
        : undefined,
  );
  await screen.findByRole('heading', { name: 'パスワードの変更が必要です' });
  expect(location.hash).toBe('#/account');
  expect(screen.queryByText(row.name)).toBeNull();
  expect(screen.queryByRole('navigation')).toBeNull();
  expect(requests).toHaveLength(1);
});
