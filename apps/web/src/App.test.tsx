import { StrictMode } from 'react';
import { act, cleanup, render, screen } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { App } from './App';

const message = () => screen.getByRole('status').textContent;
const ok = () => Response.json({ status: 'ok' });
const failure = 'API への通信に失敗しました';

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

function mockFetch(implementation: (request: Request) => Promise<Response>) {
  const mock = vi.fn(implementation);
  vi.stubGlobal('fetch', (request: Request) =>
    new URL(request.url).pathname === '/healthz'
      ? mock(request)
      : Promise.resolve(Response.json({}, { status: 401 })),
  );
  return mock;
}

it('shows pending and then connected on a valid health response', async () => {
  let resolve!: (response: Response) => void;
  mockFetch(
    () =>
      new Promise((done) => {
        resolve = done;
      }),
  );
  render(<App />);
  expect(message()).toBe('API に接続しています…');
  await act(async () => resolve(ok()));
  expect(message()).toBe('API に接続できました');
});

it.each([
  ['HTTP error', () => Promise.resolve(new Response('', { status: 503 }))],
  ['network error', () => Promise.reject(new TypeError('offline'))],
  ['invalid JSON', () => Promise.resolve(new Response('{'))],
  ['missing status', () => Promise.resolve(Response.json({}))],
  [
    'wrong status',
    () => Promise.resolve(Response.json({ status: 'unavailable' })),
  ],
])('shows failure for %s', async (_name, fetchResponse) => {
  mockFetch(fetchResponse);
  await act(async () => {
    render(<App />);
  });
  expect(message()).toBe(failure);
});

it('aborts at five seconds without static AbortSignal methods', async () => {
  vi.useFakeTimers();
  const originalAny = Object.getOwnPropertyDescriptor(AbortSignal, 'any');
  const originalTimeout = Object.getOwnPropertyDescriptor(
    AbortSignal,
    'timeout',
  );
  const mock = mockFetch(
    (request) =>
      new Promise((_, reject) => {
        request.signal.addEventListener(
          'abort',
          () => reject(request.signal.reason),
          { once: true },
        );
      }),
  );
  try {
    Object.defineProperty(AbortSignal, 'any', {
      configurable: true,
      value: undefined,
    });
    Object.defineProperty(AbortSignal, 'timeout', {
      configurable: true,
      value: undefined,
    });
    render(<App />);
    await act(() => vi.advanceTimersByTimeAsync(4999));
    expect(mock.mock.calls[0]?.[0].signal.aborted).toBe(false);
    await act(() => vi.advanceTimersByTimeAsync(1));
    expect(mock.mock.calls[0]?.[0].signal.aborted).toBe(true);
    expect(message()).toBe(failure);
    expect(vi.getTimerCount()).toBe(0);
  } finally {
    if (originalAny) Object.defineProperty(AbortSignal, 'any', originalAny);
    else Reflect.deleteProperty(AbortSignal, 'any');
    if (originalTimeout)
      Object.defineProperty(AbortSignal, 'timeout', originalTimeout);
    else Reflect.deleteProperty(AbortSignal, 'timeout');
  }
});

it('aborts on unmount, clears the timer and ignores late completion', async () => {
  vi.useFakeTimers();
  let resolve!: (response: Response) => void;
  const mock = mockFetch(
    () =>
      new Promise((done) => {
        resolve = done;
      }),
  );
  const { unmount } = render(<App />);
  unmount();
  expect(mock.mock.calls[0]?.[0].signal.aborted).toBe(true);
  expect(vi.getTimerCount()).toBe(0);
  await act(async () => resolve(ok()));
  expect(screen.queryByRole('status')).toBeNull();
});

it('ignores the first StrictMode effect when the second succeeds', async () => {
  const mock = mockFetch(async (request) => {
    if (request.signal.aborted) throw new Error('aborted');
    return ok();
  });
  await act(async () => {
    render(
      <StrictMode>
        <App />
      </StrictMode>,
    );
  });
  expect(mock).toHaveBeenCalledTimes(2);
  expect(mock.mock.calls[0]?.[0].signal.aborted).toBe(true);
  expect(message()).toBe('API に接続できました');
});
