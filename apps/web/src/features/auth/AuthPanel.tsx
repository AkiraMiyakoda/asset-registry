import { useEffect, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import type { components } from '../../api/generated/schema';
import { api } from '../../api/client';

type Identity = components['schemas']['Identity'];
type State = 'checking' | 'signed-out' | 'signed-in' | 'unavailable';

export function AuthPanel() {
  const [state, setState] = useState<State>('checking');
  const [identity, setIdentity] = useState<Identity>();
  const [message, setMessage] = useState('');
  const [refresh, retry] = useState(0);
  const [pending, setPending] = useState(false);
  const submitting = useRef(false);
  const alert = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const controller = new AbortController();
    setState('checking');
    void api
      .GET('/api/v1/auth/me', { signal: controller.signal, cache: 'no-store' })
      .then(({ data, response }) => {
        if (controller.signal.aborted) return;
        if (data) {
          setIdentity(data);
          setState('signed-in');
        } else {
          setIdentity(undefined);
          setState(response.status === 401 ? 'signed-out' : 'unavailable');
        }
      })
      .catch(() => {
        if (!controller.signal.aborted) setState('unavailable');
      });
    return () => controller.abort();
  }, [refresh]);

  useEffect(() => {
    if (message) alert.current?.focus();
  }, [message]);

  async function act(operation: () => Promise<void>) {
    if (submitting.current) return;
    submitting.current = true;
    setMessage('');
    setPending(true);
    try {
      await operation();
    } catch {
      setMessage('通信に失敗しました。状態を確認して再試行してください。');
    } finally {
      setPending(false);
      submitting.current = false;
    }
  }

  function signIn(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const values = new FormData(form);
    void act(async () => {
      const password = String(values.get('password') ?? '');
      if (
        Array.from(password).length < 12 ||
        Array.from(password).length > 128
      ) {
        setMessage('パスワードは12〜128文字で入力してください。');
        return;
      }
      const { data, error, response } = await api.POST('/api/v1/auth/login', {
        body: { email: String(values.get('email') ?? ''), password },
      });
      if (data) {
        form.reset();
        setIdentity(data);
        setState('signed-in');
      } else if (response.status === 409) {
        retry((value) => value + 1);
      } else {
        setMessage(error?.message ?? 'ログインできませんでした。');
      }
    });
  }

  function endSession(messageText: string) {
    setIdentity(undefined);
    setState('signed-out');
    setMessage(messageText);
  }

  function protectedAction(
    path: '/api/v1/auth/logout' | '/api/v1/auth/change-password',
    password?: { current_password: string; new_password: string },
  ) {
    void act(async () => {
      const csrf = await api.GET('/api/v1/auth/csrf', { cache: 'no-store' });
      if (!csrf.data) {
        if (csrf.response.status === 401)
          endSession('再ログインしてください。');
        else setMessage('認証状態を確認できませんでした。');
        return;
      }
      const headers = { 'X-CSRF-Token': csrf.data.csrf_token };
      const result =
        path === '/api/v1/auth/change-password' && password
          ? await api.POST(path, { headers, body: password })
          : await api.POST('/api/v1/auth/logout', { headers, body: {} });
      if (result.response.status === 204) {
        endSession(
          path === '/api/v1/auth/logout'
            ? 'ログアウトしました。'
            : '再ログインしてください。',
        );
      } else if (result.response.status === 401) {
        endSession('再ログインしてください。');
      } else {
        setMessage(result.error?.message ?? '処理に失敗しました。');
      }
    });
  }

  function changePassword(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const values = new FormData(event.currentTarget);
    const current = String(values.get('current') ?? '');
    const next = String(values.get('next') ?? '');
    if (
      next !== values.get('confirm') ||
      [current, next].some(
        (v) => Array.from(v).length < 12 || Array.from(v).length > 128,
      )
    ) {
      setMessage('パスワードは12〜128文字とし、確認欄と一致させてください。');
      return;
    }
    protectedAction('/api/v1/auth/change-password', {
      current_password: current,
      new_password: next,
    });
  }

  return (
    <section aria-label="認証">
      {message && (
        <div role="alert" tabIndex={-1} ref={alert}>
          {message}
        </div>
      )}
      {state === 'checking' && <p>認証状態を確認しています。</p>}
      {state === 'unavailable' && (
        <p>
          認証に接続できません。{' '}
          <button onClick={() => retry((v) => v + 1)}>再試行</button>
        </p>
      )}
      {state === 'signed-out' && (
        <form onSubmit={signIn}>
          <h2>ログイン</h2>
          <label>
            メールアドレス
            <input name="email" type="email" required autoComplete="username" />
          </label>
          <label>
            パスワード
            <input
              name="password"
              type="password"
              required
              autoComplete="current-password"
            />
          </label>
          <button disabled={pending}>ログイン</button>
        </form>
      )}
      {state === 'signed-in' && identity && (
        <>
          <h2>アカウント</h2>
          <p>
            {identity.user.display_name} ({identity.user.role})
          </p>
          <button
            disabled={pending}
            onClick={() => protectedAction('/api/v1/auth/logout')}
          >
            ログアウト
          </button>
          <form onSubmit={changePassword}>
            <h3>パスワード変更</h3>
            <label>
              現在のパスワード
              <input
                name="current"
                required
                type="password"
                autoComplete="current-password"
              />
            </label>
            <label>
              新しいパスワード
              <input
                name="next"
                required
                type="password"
                autoComplete="new-password"
              />
            </label>
            <label>
              新しいパスワードの確認
              <input
                name="confirm"
                required
                type="password"
                autoComplete="new-password"
              />
            </label>
            <button disabled={pending}>変更する</button>
          </form>
        </>
      )}
    </section>
  );
}
