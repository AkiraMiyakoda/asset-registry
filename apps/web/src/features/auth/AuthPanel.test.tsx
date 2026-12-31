import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import type { components } from '../../api/generated/schema';

import { AuthPanel } from './AuthPanel';

const identity: components['schemas']['Identity'] = {
  user: {
    id: '6f602597-fc74-4566-a7b5-d4472a06d593',
    email: 'test@example.com',
    display_name: 'テスト',
    role: 'ADMIN',
    is_active: true,
  },
  session_epoch: 'a'.repeat(64),
  must_change_password: false,
  expires_at: '2026-12-25T05:00:00Z',
};
const password = 'test-only long passphrase';
const error = (status: number) =>
  Response.json({ message: '再試行してください。' }, { status });

function prepare(handlers: Record<string, () => Response | Promise<Response>>) {
  history.replaceState(null, '', '#/account');
  vi.stubGlobal('navigator', {
    ...navigator,
    locks: {
      request: (_name: string, _options: unknown, fn: () => Promise<void>) =>
        fn(),
    },
  });
  const fetch = vi.fn((request: Request) => {
    const handler =
      handlers[new URL(request.url).pathname.split('/').at(-1) ?? ''];
    if (!handler) throw new Error('Unexpected test request');
    return Promise.resolve(handler());
  });
  vi.stubGlobal('fetch', fetch);
  return fetch;
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

async function submitLogin(value = password) {
  await screen.findByRole('heading', { name: 'ログイン' });
  fireEvent.change(screen.getByLabelText('メールアドレス'), {
    target: { value: 'test@example.com' },
  });
  fireEvent.change(screen.getByLabelText('パスワード', { exact: true }), {
    target: { value },
  });
  fireEvent.click(screen.getByRole('button', { name: /^ログイン$/ }));
}

it('logs in and logs out with the CSRF acquisition request', async () => {
  let signedIn = false;
  const fetch = prepare({
    me: () => (signedIn ? Response.json(identity) : error(401)),
    login: () => {
      signedIn = true;
      return Response.json(identity);
    },
    csrf: () => Response.json({ csrf_token: 'test-csrf-value' }),
    logout: () => new Response(null, { status: 204 }),
  });
  render(<AuthPanel />);
  await submitLogin();
  await screen.findByText('テスト (ADMIN)');
  fireEvent.click(screen.getByRole('button', { name: 'ログアウト' }));
  await screen.findByText('ログアウトしました。');
  expect(fetch.mock.lastCall?.[0].headers.get('X-CSRF-Token')).toBe(
    'test-csrf-value',
  );
  expect(window.localStorage.length).toBe(0);
});

it.each([401, 403, 422, 429])(
  'shows the login error for %i',
  async (status) => {
    prepare({ me: () => error(401), login: () => error(status) });
    render(<AuthPanel />);
    await submitLogin();
    expect((await screen.findByRole('alert')).textContent).toBe(
      'ログインできませんでした。入力を確認してください。',
    );
  },
);

it.each([11, 12, 128, 129])(
  'counts Unicode code points for a login of length %i',
  async (length) => {
    const login = vi.fn(() => error(401));
    prepare({ me: () => error(401), login });
    render(<AuthPanel />);
    await submitLogin('🔑'.repeat(length));
    const alert = await screen.findByRole('alert');
    if (length === 12 || length === 128) {
      expect(login).toHaveBeenCalledOnce();
      expect(alert.textContent).toContain('ログインできませんでした');
    } else {
      expect(login).not.toHaveBeenCalled();
      expect(alert.textContent).toContain('12〜128文字');
    }
  },
);

it('handles connection failure and retries the status check', async () => {
  let online = false;
  prepare({
    me: () => (online ? error(401) : Promise.reject(new TypeError('offline'))),
  });
  render(<AuthPanel />);
  const retry = await screen.findByRole('button', { name: '再試行' });
  online = true;
  fireEvent.click(retry);
  await screen.findByRole('heading', { name: 'ログイン' });
  expect(screen.queryByRole('alert')).toBeNull();
});

it('validates the confirmation and changes the password', async () => {
  const fetch = prepare({
    me: () => Response.json(identity),
    csrf: () => Response.json({ csrf_token: 'test-csrf-value' }),
    'change-password': () => new Response(null, { status: 204 }),
  });
  render(<AuthPanel />);
  await screen.findByRole('heading', { name: 'アカウント' });
  const fill = (name: string, value: string) =>
    fireEvent.change(screen.getByLabelText(name, { exact: true }), {
      target: { value },
    });
  fill('現在のパスワード', password);
  fill('新しいパスワード', 'replacement long secret');
  fill('新しいパスワードの確認', 'different long secret');
  fireEvent.click(screen.getByRole('button', { name: '変更する' }));
  await screen.findByRole('alert');
  expect(fetch.mock.calls.length).toBe(3);
  expect(screen.getAllByDisplayValue('')).toHaveLength(3);
  fill('現在のパスワード', password);
  fill('新しいパスワード', 'replacement long secret');
  fill('新しいパスワードの確認', 'replacement long secret');
  fireEvent.click(screen.getByRole('button', { name: '変更する' }));
  await waitFor(() =>
    expect(screen.getByRole('alert').textContent).toBe(
      '再ログインしてください。',
    ),
  );
});

it('shows the server retry time and falls back when the header is invalid', async () => {
  let valid = true;
  prepare({
    me: () => error(401),
    login: () =>
      Response.json(
        {},
        {
          status: 429,
          headers: { 'Retry-After': valid ? '60' : 'not-a-time' },
        },
      ),
  });
  render(<AuthPanel />);
  await submitLogin();
  expect((await screen.findByRole('alert')).textContent).toContain(
    '再試行できる時刻',
  );
  valid = false;
  await submitLogin();
  await waitFor(() =>
    expect(screen.getByRole('alert').textContent).toBe(
      'ログインできませんでした。入力を確認してください。',
    ),
  );
});

it('discards an older identity response after a newer focus refresh', async () => {
  let completeOld!: (value: Response) => void;
  let first = true;
  const run = prepare({
    me: () => {
      if (!first) return error(401);
      first = false;
      return new Promise((resolve) => {
        completeOld = resolve;
      });
    },
  });
  render(<AuthPanel />);
  await waitFor(() => expect(run).toHaveBeenCalledTimes(1));
  fireEvent.focus(window);
  await screen.findByRole('heading', { name: 'ログイン' });
  await act(async () => completeOld(Response.json(identity)));
  expect(screen.queryByText('テスト (ADMIN)')).toBeNull();
});

it('times out a pending authentication read and offers recovery', async () => {
  vi.useFakeTimers();
  const fetch = prepare({});
  fetch.mockImplementation(
    (request) =>
      new Promise((_, reject) => {
        request.signal.addEventListener(
          'abort',
          () => reject(new Error('aborted')),
          { once: true },
        );
      }),
  );
  try {
    render(<AuthPanel />);
    await act(() => vi.advanceTimersByTimeAsync(7999));
    expect(screen.queryByRole('alert')).toBeNull();
    await act(() => vi.advanceTimersByTimeAsync(1));
    expect(screen.getByRole('button', { name: '再試行' })).toBeTruthy();
    expect(fetch.mock.calls[0]?.[0].signal.aborted).toBe(true);
  } finally {
    vi.useRealTimers();
  }
});

it('clears a lock timeout after manual recovery', async () => {
  vi.useFakeTimers();
  prepare({ me: () => error(401) });
  let first = true;
  const locks = vi.fn(
    (
      _name: string,
      { signal }: { signal: AbortSignal },
      fn: () => Promise<void>,
    ): Promise<void> => {
      if (!first) return fn();
      first = false;
      return new Promise<void>((_, reject) => {
        signal.addEventListener('abort', () => reject(new Error('timeout')), {
          once: true,
        });
      });
    },
  );
  vi.stubGlobal('navigator', { locks: { request: locks } });
  try {
    render(<AuthPanel />);
    await act(() => vi.advanceTimersByTimeAsync(8000));
    expect(screen.getByRole('alert')).toBeTruthy();
    await act(async () =>
      fireEvent.click(screen.getByRole('button', { name: '再試行' })),
    );
    expect(screen.getByRole('heading', { name: 'ログイン' })).toBeTruthy();
    expect(screen.queryByRole('alert')).toBeNull();
  } finally {
    vi.useRealTimers();
  }
});

it('recovers after a different session rejected the stale operation', async () => {
  let csrf = 'first-session';
  const fetch = prepare({
    me: () => Response.json(identity),
    csrf: () => Response.json({ csrf_token: csrf }),
  });
  render(<AuthPanel />);
  await screen.findByRole('heading', { name: 'アカウント' });
  csrf = 'second-session';
  fireEvent.click(screen.getByRole('button', { name: 'ログアウト' }));
  expect((await screen.findByRole('alert')).textContent).toContain(
    '認証状態が変更',
  );
  fireEvent.click(screen.getByRole('button', { name: '再試行' }));
  await screen.findByRole('heading', { name: 'アカウント' });
  expect(screen.queryByRole('alert')).toBeNull();
  expect(fetch.mock.calls.some(([request]) => request.method === 'POST')).toBe(
    false,
  );
});

it('recovers from a lost logout response without replaying the mutation', async () => {
  let signedIn = true;
  const logout = vi.fn(() => {
    signedIn = false;
    return Promise.reject(new Error('lost response'));
  });
  prepare({
    me: () => (signedIn ? Response.json(identity) : error(401)),
    csrf: () => Response.json({ csrf_token: 'test-token' }),
    logout,
  });
  render(<AuthPanel />);
  await screen.findByRole('heading', { name: 'アカウント' });
  fireEvent.click(screen.getByRole('button', { name: 'ログアウト' }));
  expect((await screen.findByRole('alert')).textContent).toContain(
    '処理結果を確認できません',
  );
  fireEvent.click(screen.getByRole('button', { name: '再試行' }));
  await screen.findByRole('heading', { name: 'ログイン' });
  expect(screen.queryByRole('alert')).toBeNull();
  expect(logout).toHaveBeenCalledTimes(1);
});

it('explains Web Locks availability without sending an authentication request', async () => {
  const fetch = prepare({ me: () => error(401) });
  vi.stubGlobal('navigator', {});
  render(<AuthPanel />);
  expect((await screen.findByRole('alert')).textContent).toContain('Web Locks');
  expect(fetch).not.toHaveBeenCalled();
});

it('offers session recovery on a logout service failure', async () => {
  const logout = vi.fn(() => error(503));
  prepare({
    me: () => Response.json(identity),
    csrf: () => Response.json({ csrf_token: 'test' }),
    logout,
  });
  render(<AuthPanel />);
  fireEvent.click(await screen.findByText('ログアウト'));
  fireEvent.click(await screen.findByText('再試行'));
  await screen.findByText('テスト (ADMIN)');
  expect(logout).toHaveBeenCalledTimes(1);
});

const limited = { ...identity, must_change_password: true };
const requiredTitle = 'パスワードの変更が必要です';
const csrfReply = () => Response.json({ csrf_token: 'test-only-binding' });
function assertRestricted() {
  expect(screen.getByRole('heading', { name: requiredTitle })).toBeTruthy();
  expect(screen.queryAllByRole('link')).toHaveLength(0);
  expect(screen.queryAllByRole('navigation')).toHaveLength(0);
  expect(screen.queryByText(/資産総数|メールアドレス|本人UUID/)).toBeNull();
  expect(location.hash).toBe('#/account');
}
function enterChange() {
  for (const label of [
    '現在のパスワード',
    '新しいパスワード',
    '新しいパスワードの確認',
  ]) {
    fireEvent.change(screen.getByLabelText(label, { exact: true }), {
      target: {
        value: label === '現在のパスワード' ? password : 'second mock phrase',
      },
    });
  }
  return screen.getByRole('button', { name: '変更する' });
}

it.each(['ADMIN', 'MEMBER'])(
  'confines %s on deep links and Back without a business read',
  async (role) => {
    const fetch = prepare({
      me: () => Response.json({ ...limited, user: { ...limited.user, role } }),
      csrf: csrfReply,
    });
    history.replaceState(null, '', '#/assets?q=example');
    render(<AuthPanel />);
    const title = await screen.findByRole('heading', { name: requiredTitle });
    expect(document.activeElement).toBe(title);
    assertRestricted();
    for (const [event, hash] of [
      ['popstate', '#/loans'],
      ['hashchange', '#/dashboard'],
      ['pageshow', '#/assets/new'],
    ] as const) {
      history.replaceState(null, '', hash);
      fireEvent(window, new Event(event));
      await waitFor(assertRestricted);
    }
    for (const [r] of fetch.mock.calls) {
      expect(r.method).toBe('GET');
      expect(['/api/v1/auth/me', '/api/v1/auth/csrf']).toContain(
        new URL(r.url).pathname,
      );
    }
  },
);

it('confirms the flag at login, clears secrets, and requires a fresh login after change', async () => {
  let actor: typeof limited | undefined;
  const write = vi.fn(() => {
    actor = undefined;
    return new Response(null, { status: 204 });
  });
  const fetch = prepare({
    me: () => (actor ? Response.json(actor) : error(401)),
    login: () => {
      actor = limited;
      return Response.json(actor);
    },
    csrf: csrfReply,
    'change-password': write,
  });
  render(<AuthPanel />);
  await submitLogin();
  await screen.findByRole('heading', { name: requiredTitle });
  assertRestricted();
  const submit = enterChange();
  const fields = Array.from(
    document.querySelectorAll<HTMLInputElement>('input'),
  );
  expect(fields.map((field) => field.type)).toEqual([
    'password',
    'password',
    'password',
  ]);
  expect(fields.map((field) => field.autocomplete)).toEqual([
    'current-password',
    'new-password',
    'new-password',
  ]);
  fireEvent.click(submit);
  fireEvent.click(submit);
  expect(fields.every((field) => field.value === '')).toBe(true);
  await screen.findByRole('heading', { name: 'ログイン' });
  expect(screen.getByRole('alert').textContent).toContain(
    '新しいパスワードで再ログイン',
  );
  expect(write).toHaveBeenCalledTimes(1);
  const sent = fetch.mock.calls
    .map(([r]) => r)
    .filter((r) => r.method === 'POST');
  expect(sent).toHaveLength(2);
  expect(await sent[1]!.clone().json()).toEqual({
    current_password: password,
    new_password: 'second mock phrase',
  });
  expect(sent[1]!.headers.get('X-CSRF-Token')).toBe('test-only-binding');
  expect(document.querySelectorAll('input[type=password]')).toHaveLength(1);
  expect(screen.getByLabelText('メールアドレス')).toHaveProperty('value', '');
  expect(window.localStorage.length).toBe(0);
  expect(window.sessionStorage.length).toBe(0);
});

it('leaves the change-only view through logout', async () => {
  const logout = vi.fn(() => new Response(null, { status: 204 }));
  prepare({ me: () => Response.json(limited), csrf: csrfReply, logout });
  render(<AuthPanel />);
  await screen.findByRole('heading', { name: requiredTitle });
  enterChange();
  fireEvent.click(screen.getByRole('button', { name: 'ログアウト' }));
  await screen.findByRole('heading', { name: 'ログイン' });
  expect(logout).toHaveBeenCalledTimes(1);
  expect(screen.queryByLabelText('現在のパスワード')).toBeNull();
});

it.each([undefined, null, 'false', 0, 1])(
  'does not default a malformed change flag (%s) to false',
  async (flag) => {
    const fetch = prepare({
      me: () => Response.json({ ...identity, must_change_password: flag }),
    });
    render(<AuthPanel />);
    await screen.findByRole('button', { name: '再試行' });
    expect(fetch).toHaveBeenCalledTimes(1);
    expect(screen.getByRole('alert').textContent).toContain('本人情報');
    expect(screen.queryByRole('navigation')).toBeNull();
    expect(screen.queryByText(identity.user.email)).toBeNull();
  },
);

it.each(['id', 'display_name', 'email', 'role', 'is_active'])(
  'blocks a missing user field: %s',
  async (field) => {
    const fetch = prepare({
      me: () =>
        Response.json({
          ...identity,
          user: { ...identity.user, [field]: undefined },
        }),
    });
    render(<AuthPanel />);
    await screen.findByRole('button', { name: '再試行' });
    expect(fetch).toHaveBeenCalledOnce();
    expect(screen.queryByRole('navigation')).toBeNull();
  },
);

it.each(['expires_at', 'session_epoch', 'user'])(
  'blocks missing identity field: %s',
  async (field) => {
    const fetch = prepare({
      me: () => Response.json({ ...identity, [field]: undefined }),
    });
    render(<AuthPanel />);
    await screen.findByRole('button', { name: '再試行' });
    expect(fetch).toHaveBeenCalledOnce();
    expect(screen.queryByRole('navigation')).toBeNull();
  },
);

it('requires the login identity even if a later read would have succeeded', async () => {
  let active = false;
  const me = vi.fn(() => (active ? Response.json(identity) : error(401)));
  prepare({
    me,
    csrf: csrfReply,
    login: () => {
      active = true;
      return Response.json({ ...identity, must_change_password: undefined });
    },
  });
  render(<AuthPanel />);
  await submitLogin();
  await screen.findByRole('button', { name: '再試行' });
  expect(screen.queryByRole('navigation')).toBeNull();
  expect(me).toHaveBeenCalledOnce();
});

it('rejects a changed restriction between login and the stable read', async () => {
  let active = false;
  prepare({
    me: () => (active ? Response.json(identity) : error(401)),
    csrf: csrfReply,
    login: () => {
      active = true;
      return Response.json(limited);
    },
  });
  render(<AuthPanel />);
  await submitLogin();
  await screen.findByRole('button', { name: '再試行' });
  expect(screen.queryByRole('navigation')).toBeNull();
});

it.each([undefined, true])(
  'fails closed on an inconsistent final read: %s',
  async (flag) => {
    let reads = 0;
    prepare({
      me: () =>
        Response.json(
          ++reads === 1
            ? identity
            : { ...identity, must_change_password: flag },
        ),
      csrf: csrfReply,
    });
    render(<AuthPanel />);
    await screen.findByRole('button', { name: '再試行' });
    expect(screen.queryByRole('navigation')).toBeNull();
  },
);

it('rejects a missing CSRF value before showing any protected content', async () => {
  const me = vi.fn(() => Response.json(identity));
  prepare({ me, csrf: () => Response.json({}) });
  render(<AuthPanel />);
  await screen.findByRole('button', { name: '再試行' });
  expect(me).toHaveBeenCalledOnce();
  expect(screen.queryByRole('navigation')).toBeNull();
});

it.each(['user', 'role', 'epoch', 'restriction', 'csrf'] as const)(
  'stops a change before POST when %s changes',
  async (key) => {
    let other = false;
    const submit = vi.fn(() => new Response(null, { status: 204 }));
    prepare({
      me: () =>
        Response.json(
          !other
            ? limited
            : {
                ...limited,
                user: {
                  ...identity.user,
                  id:
                    key === 'user'
                      ? '5dc3df83-6aef-4f15-acba-9221bb143936'
                      : identity.user.id,
                  role: key === 'role' ? 'MEMBER' : identity.user.role,
                },
                session_epoch:
                  key === 'epoch' ? 'b'.repeat(64) : identity.session_epoch,
                must_change_password: key !== 'restriction',
              },
        ),
      csrf: () =>
        other && key === 'csrf'
          ? Response.json({ csrf_token: 'different-fixture' })
          : csrfReply(),
      'change-password': submit,
    });
    render(<AuthPanel />);
    await screen.findByRole('heading', { name: requiredTitle });
    other = true;
    fireEvent.click(enterChange());
    await screen.findByRole('button', { name: '再試行' });
    expect(submit).not.toHaveBeenCalled();
    expect(screen.queryByLabelText('現在のパスワード')).toBeNull();
  },
);

it('clears temporary input on cancellation, never submits a local mismatch', async () => {
  const fetch = prepare({ me: () => Response.json(limited), csrf: csrfReply });
  render(<AuthPanel />);
  await screen.findByRole('heading', { name: requiredTitle });
  enterChange();
  fireEvent.click(screen.getByRole('button', { name: '入力を取り消す' }));
  expect(screen.getAllByDisplayValue('')).toHaveLength(3);
  const submit = enterChange();
  fireEvent.change(screen.getByLabelText('新しいパスワードの確認'), {
    target: { value: password },
  });
  fireEvent.click(submit);
  await screen.findByRole('alert');
  expect(screen.getAllByDisplayValue('')).toHaveLength(3);
  expect(fetch).toHaveBeenCalledTimes(3);
});

it.each([401, 403, 409, 422, 429, 503])(
  'clears secrets and never replays a change on %i',
  async (status) => {
    const write = vi.fn(() =>
      Response.json(
        {
          code: status === 409 ? 'AUTH_VERSION_LIMIT' : 'CONFLICT',
          message: 'untrusted detail',
        },
        { status },
      ),
    );
    prepare({
      me: () => Response.json(limited),
      csrf: csrfReply,
      'change-password': write,
    });
    render(<AuthPanel />);
    await screen.findByRole('heading', { name: requiredTitle });
    fireEvent.click(enterChange());
    const alert = await screen.findByRole('alert');
    expect(alert.textContent).not.toContain('untrusted detail');
    if (status === 401)
      await screen.findByRole('heading', { name: 'ログイン' });
    if (status === 409) expect(alert.textContent).toContain('保守');
    if (status === 403 || status === 503) {
      fireEvent.click(screen.getByRole('button', { name: '再試行' }));
      await screen.findByRole('heading', { name: requiredTitle });
    }
    expect(
      Array.from(document.querySelectorAll('input')).every(
        (control) => !control.value,
      ),
    ).toBe(true);
    expect(screen.queryByRole('navigation')).toBeNull();
    expect(write).toHaveBeenCalledOnce();
  },
);

it('discards an old completion after a new user becomes current', async () => {
  let release!: (reply: Response) => void;
  let view = limited;
  const write = vi.fn(
    () =>
      new Promise<Response>((finish) => {
        release = finish;
      }),
  );
  prepare({
    me: () => Response.json(view),
    csrf: csrfReply,
    'change-password': write,
  });
  render(<AuthPanel />);
  await screen.findByRole('heading', { name: requiredTitle });
  fireEvent.click(enterChange());
  await waitFor(() => expect(write).toHaveBeenCalledOnce());
  view = {
    ...identity,
    session_epoch: 'c'.repeat(64),
    user: {
      ...identity.user,
      id: '5dc3df83-6aef-4f15-acba-9221bb143936',
      display_name: '交代後',
    },
  };
  history.replaceState(null, '', '#/account');
  fireEvent(window, new Event('pageshow'));
  await screen.findByRole('heading', { name: 'アカウント' });
  await act(async () => release(new Response(null, { status: 204 })));
  expect(screen.getByText('交代後 (ADMIN)')).toBeTruthy();
  expect(screen.queryByRole('alert')).toBeNull();
  expect(screen.getAllByDisplayValue('')).toHaveLength(3);
});

it('replaces a normal account and drops input even for a new epoch of the same user', async () => {
  let actor = identity;
  prepare({ me: () => Response.json(actor), csrf: csrfReply });
  render(<AuthPanel />);
  await screen.findByRole('heading', { name: 'アカウント' });
  enterChange();
  actor = { ...limited, session_epoch: 'b'.repeat(64) };
  fireEvent(window, new Event('focus'));
  await screen.findByRole('heading', { name: requiredTitle });
  assertRestricted();
  expect(screen.getAllByDisplayValue('')).toHaveLength(3);
});

it('clears a displayed form on pagehide and checks the flag again on restoration', async () => {
  let view = identity;
  prepare({ me: () => Response.json(view), csrf: csrfReply });
  render(<AuthPanel />);
  await screen.findByRole('heading', { name: 'アカウント' });
  enterChange();
  const field = screen.getByLabelText<HTMLInputElement>('現在のパスワード');
  fireEvent(window, new Event('pagehide'));
  expect(field.value).toBe('');
  expect(screen.queryByText(identity.user.email)).toBeNull();
  expect(screen.queryByRole('navigation')).toBeNull();
  view = limited;
  fireEvent(window, new Event('pageshow'));
  await screen.findByRole('heading', { name: requiredTitle });
  assertRestricted();
  expect(screen.getAllByDisplayValue('')).toHaveLength(3);
});

it.each([
  {},
  { code: 'CURRENT_PASSWORD_INVALID' },
  { code: 'PASSWORD_UNCHANGED' },
])('keeps change-only after a validation error: %j', async (details) => {
  const send = vi.fn(() => Response.json(details, { status: 422 }));
  prepare({
    me: () => Response.json(limited),
    csrf: csrfReply,
    'change-password': send,
  });
  render(<AuthPanel />);
  await screen.findByRole('heading', { name: requiredTitle });
  fireEvent.click(enterChange());
  const alert = await screen.findByRole('alert');
  if (details.code) {
    checkPasswordField(
      details.code === 'CURRENT_PASSWORD_INVALID' ? 'current' : 'next',
    );
  } else expect(document.activeElement).toBe(alert);
  expect(screen.getAllByDisplayValue('')).toHaveLength(3);
  assertRestricted();
  expect(send).toHaveBeenCalledOnce();
});

it.each([1, 2])(
  'removes the change form when session expires on preflight read %i',
  async (index) => {
    let remaining = 2 + index;
    const submit = vi.fn();
    prepare({
      me: () => (--remaining > 0 ? Response.json(limited) : error(401)),
      csrf: csrfReply,
      'change-password': submit,
    });
    render(<AuthPanel />);
    await screen.findByRole('heading', { name: requiredTitle });
    fireEvent.click(enterChange());
    await screen.findByRole('heading', { name: 'ログイン' });
    expect(submit).not.toHaveBeenCalled();
    expect(screen.getByRole('alert').textContent).toContain('再ログイン');
    expect(screen.queryByText(identity.user.email)).toBeNull();
  },
);

it.each(['bad-time', '2028-02-30T12:10:03Z', '2028-01-01T24:00:00Z'])(
  'does not render a normalized invalid deadline %s',
  async (value) => {
    const fetch = prepare({
      me: () => Response.json({ ...identity, expires_at: value }),
    });
    render(<AuthPanel />);
    await screen.findByRole('button', { name: '再試行' });
    expect(fetch).toHaveBeenCalledOnce();
    expect(screen.queryByRole('navigation')).toBeNull();
  },
);

it('keeps the normal login landing after an explicit fresh login', async () => {
  let view: typeof identity | undefined = limited;
  const login = vi.fn(() => {
    view = { ...identity, session_epoch: 'f'.repeat(64) };
    return Response.json(view);
  });
  prepare({
    me: () => (view ? Response.json(view) : error(401)),
    csrf: csrfReply,
    login,
    'change-password': () => {
      view = undefined;
      return new Response(null, { status: 204 });
    },
    dashboard: () => error(503),
  });
  render(<AuthPanel />);
  await screen.findByRole('heading', { name: requiredTitle });
  fireEvent.click(enterChange());
  await screen.findByRole('heading', { name: 'ログイン' });
  expect(login).not.toHaveBeenCalled();
  await submitLogin('second mock phrase');
  await screen.findByRole('link', { name: 'ダッシュボード' });
  expect(screen.queryByText(requiredTitle)).toBeNull();
  expect(login).toHaveBeenCalledOnce();
  expect(location.hash).toBe('#/dashboard');
});

it('checks session status only after losing the change reply', async () => {
  let view = true;
  const send = vi.fn(() => {
    view = false;
    return Promise.reject(new Error('mock offline'));
  });
  prepare({
    me: () => (view ? Response.json(limited) : error(401)),
    csrf: csrfReply,
    'change-password': send,
  });
  render(<AuthPanel />);
  await screen.findByRole('heading', { name: requiredTitle });
  fireEvent.click(enterChange());
  fireEvent.click(await screen.findByRole('button', { name: '再試行' }));
  await screen.findByRole('heading', { name: 'ログイン' });
  expect(send).toHaveBeenCalledOnce();
  expect(screen.queryByText('mock offline')).toBeNull();
});

it('observes a restriction-only change across tabs and refuses to restore the prior form', async () => {
  class TestChannel extends EventTarget {
    close = vi.fn();
    postMessage = vi.fn();
  }
  const bus = new TestChannel();
  vi.stubGlobal(
    'BroadcastChannel',
    vi.fn(function () {
      return bus;
    }),
  );
  let view = identity;
  const fetch = prepare({ me: () => Response.json(view), csrf: csrfReply });
  render(<AuthPanel />);
  await screen.findByRole('heading', { name: 'アカウント' });
  enterChange();
  const prior = screen.getByLabelText<HTMLInputElement>('現在のパスワード');
  view = limited;
  await act(async () => {
    bus.dispatchEvent(new MessageEvent('message', { data: 'changed' }));
  });
  await screen.findByRole('heading', { name: requiredTitle });
  expect(prior.value).toBe('');
  assertRestricted();
  expect(screen.getAllByDisplayValue('')).toHaveLength(3);
  expect(fetch.mock.calls.every(([request]) => request.method === 'GET')).toBe(
    true,
  );
});

it('drops a revoked session on visibility restore with no write', async () => {
  let expired = false;
  const write = vi.fn();
  prepare({
    me: () => (expired ? error(401) : Response.json(limited)),
    csrf: csrfReply,
    'change-password': write,
  });
  render(<AuthPanel />);
  await screen.findByRole('heading', { name: requiredTitle });
  enterChange();
  expired = true;
  fireEvent(document, new Event('visibilitychange'));
  await screen.findByRole('heading', { name: 'ログイン' });
  expect(screen.queryByLabelText('現在のパスワード')).toBeNull();
  expect(screen.queryByText(identity.user.email)).toBeNull();
  expect(write).not.toHaveBeenCalled();
});

function checkPasswordField(target: string) {
  const notice = screen.getByRole('alert');
  expect(notice.textContent).toContain('3項目');
  const inputs = document.querySelectorAll<HTMLInputElement>(
    'input[type=password]',
  );
  expect(inputs).toHaveLength(3);
  for (const input of inputs) {
    expect(input.value).toBe('');
    const affected = input.name === target;
    expect(input.getAttribute('aria-invalid')).toBe(affected ? 'true' : null);
    expect(
      input.getAttribute('aria-describedby')?.split(' ').includes(notice.id),
    ).toBe(affected);
    expect(input === document.activeElement).toBe(affected);
  }
}

it.each([false, true])(
  '本人変更で3欄を消去し、同じ入力エラーの再発時にも該当欄へ案内する（強制=%s）',
  async (forced) => {
    const send = vi.fn();
    prepare({
      me: () => Response.json(forced ? limited : identity),
      csrf: csrfReply,
      'change-password': send,
    });
    render(<AuthPanel />);
    await screen.findByRole('heading', {
      name: forced ? requiredTitle : 'アカウント',
    });
    for (const [name, value] of [
      ['current', 'short'],
      ['next', 'あ'.repeat(129)],
      ['confirm', 'different mock text'],
      ['confirm', ''],
    ] as const) {
      const submit = enterChange();
      const input = document.querySelector<HTMLInputElement>(
        'input[name=' + name + ']',
      )!;
      fireEvent.change(input, { target: { value } });
      fireEvent.click(submit);
      checkPasswordField(name);
      expect(send).not.toHaveBeenCalled();
    }
    const first = document.querySelector<HTMLInputElement>(
      'input[name=current]',
    )!;
    fireEvent.input(first, { target: { value: 'example' } });
    expect(screen.queryByRole('alert')).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: '入力を取り消す' }));
    expect(first.value).toBe('');
    expect(first.getAttribute('aria-invalid')).toBeNull();
    expect(document.activeElement).toBe(first);
  },
);

it.each([false, true])(
  '本人変更の項目別拒否後も値を保持せず再入力へ案内（強制=%s）',
  async (forced) => {
    const send = vi.fn(() =>
      Response.json({ code: 'CURRENT_PASSWORD_INVALID' }, { status: 422 }),
    );
    prepare({
      me: () => Response.json(forced ? limited : identity),
      csrf: csrfReply,
      'change-password': send,
    });
    render(<AuthPanel />);
    await screen.findByRole('heading', {
      name: forced ? requiredTitle : 'アカウント',
    });
    fireEvent.click(enterChange());
    await screen.findByRole('alert');
    checkPasswordField('current');
    expect(send).toHaveBeenCalledTimes(1);
  },
);
