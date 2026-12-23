import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { AuthPanel } from './AuthPanel';

const identity = {
  user: {
    id: '6f602597-fc74-4566-a7b5-d4472a06d593',
    email: 'test@example.com',
    display_name: 'テスト',
    role: 'ADMIN',
    is_active: true,
  },
  expires_at: '2026-12-25T05:00:00Z',
};
const password = 'test-only long passphrase';
const error = (status: number) =>
  Response.json({ message: '再試行してください。' }, { status });

function prepare(handlers: Record<string, () => Response | Promise<Response>>) {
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

async function submitLogin() {
  await screen.findByRole('heading', { name: 'ログイン' });
  fireEvent.change(screen.getByLabelText('メールアドレス'), {
    target: { value: 'test@example.com' },
  });
  fireEvent.change(screen.getByLabelText('パスワード', { exact: true }), {
    target: { value: password },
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
