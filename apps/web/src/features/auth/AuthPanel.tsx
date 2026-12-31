import { useCallback, useEffect, useRef, useState } from 'react';
import type { FormEvent } from 'react';

import { api } from '../../api/client';
import type { components } from '../../api/generated/schema';

import {
  lockName,
  timeoutMs,
  sameIdentity,
  sameSession,
  snapshot,
  validIdentity,
  UnconfirmedIdentity,
  type Snapshot,
} from './session';
import {
  confirmedRoute,
  discardSearch,
  list,
  loans,
  dashboard,
} from '../assets/model';
import { Assets } from '../assets/Assets';
import { Users } from '../users/Users';
import {
  management,
  directory,
  initial,
  type Query,
  type Writer,
} from '../users/model';
type PasswordField = 'current' | 'next' | 'confirm';
type State = 'checking' | 'signed-out' | 'signed-in' | 'unavailable';
const account = '#/account';

function sessionRoute(view: Snapshot) {
  const identity = view.identity;
  if (identity.must_change_password === false && management(location.hash)) {
    const epoch = identity.session_epoch;
    const hash =
      history.state?.session_epoch && history.state.session_epoch !== epoch
        ? directory
        : location.hash.split('?')[0]!;
    history.replaceState({ session_epoch: epoch }, '', hash);
    return hash;
  }
  if (identity.must_change_password === false)
    return confirmedRoute(identity.session_epoch);
  // A change-only session cannot resume a bookmarked business route.
  history.replaceState({ session_epoch: identity.session_epoch }, '', account);
  return account;
}

function retryTime(value: string | null): string | undefined {
  if (!value || !/^\d{1,8}$/.test(value)) return;
  const seconds = Number(value);
  if (seconds < 1 || seconds > 900) return;
  return new Date(Date.now() + seconds * 1000).toLocaleTimeString('ja-JP');
}

export function AuthPanel({ userWrites }: { userWrites?: Writer } = {}) {
  const [query, setQuery] = useState<Query>(initial);
  const [state, setState] = useState<State>('checking');
  const [session, setIdentity] = useState<Snapshot>();
  const [message, setMessage] = useState('');
  const [problem, setProblem] = useState<{ field: PasswordField }>();
  function passwordError(field: PasswordField, text: string) {
    setProblem({ field });
    setMessage(text + ' 3項目を再入力してください。');
  }
  const [pending, setPending] = useState(false);
  const credentials = useRef<HTMLFormElement>(null);
  const current = useRef<Snapshot | undefined>(undefined);
  const work = useRef<AbortController | undefined>(undefined);
  const writing = useRef(false);
  const channel = useRef<BroadcastChannel | undefined>(undefined);
  const alert = useRef<HTMLDivElement>(null);

  const identity = session?.identity;
  const restricted = identity?.must_change_password !== false;
  const [route, setRoute] = useState({
    hash: '',
    generation: 0,
    signal: new AbortController().signal,
  });
  const lifetime = useRef<AbortController | undefined>(undefined);
  const protectedUI = useRef<HTMLDivElement>(null);
  const generation = useRef(0);
  const show = useCallback((view?: Snapshot, keepQuery = false) => {
    if (!keepQuery) setQuery(initial);
    credentials.current?.reset();
    setProblem(undefined);
    current.current = view;
    lifetime.current?.abort();
    const controller = new AbortController();
    lifetime.current = controller;
    setRoute({
      hash: view ? sessionRoute(view) : '',
      generation: ++generation.current,
      signal: controller.signal,
    });
    setIdentity(view);
    setState(view ? 'signed-in' : 'signed-out');
  }, []);

  const signedOut = useCallback(() => {
    discardSearch();
    show();
    setMessage('');
  }, [show]);

  const run = useCallback(
    async (
      operation: (signal: AbortSignal, live: () => boolean) => Promise<void>,
      write = false,
    ) => {
      work.current?.abort();
      const controller = new AbortController();
      work.current = controller;
      const live = () =>
        work.current === controller && !controller.signal.aborted;
      const timer = window.setTimeout(() => controller.abort(), timeoutMs);
      writing.current = write;
      setPending(write);
      try {
        if (!navigator.locks) {
          discardSearch();
          show();
          setState('unavailable');
          setMessage(
            'このブラウザー環境では認証に必要な Web Locks を利用できません。HTTPS またはローカル開発用の対応ブラウザーで開いてください。',
          );
          return;
        }
        await navigator.locks.request(
          lockName,
          { signal: controller.signal },
          () => operation(controller.signal, live),
        );
      } catch (error) {
        if (work.current !== controller) return;
        discardSearch();
        show();
        setState('unavailable');
        if (write) channel.current?.postMessage('changed');
        if (error instanceof UnconfirmedIdentity) {
          setMessage(
            '本人情報が不足しているか、確認中に変わりました。業務画面を開かずに認証状態を再確認してください。',
          );
          return;
        }
        setMessage(
          write
            ? '処理結果を確認できませんでした。状態を再確認してください。'
            : '認証に接続できません。状態を再確認してください。',
        );
      } finally {
        window.clearTimeout(timer);
        if (work.current === controller) {
          work.current = undefined;
          writing.current = false;
          setPending(false);
        }
      }
    },
    [show],
  );

  const refresh = useCallback(
    (preserve = false, rejected?: Snapshot) => {
      const previous = current.current;
      const prior = preserve ? previous : undefined;
      if (protectedUI.current) protectedUI.current.hidden = true;
      if (!prior) {
        show(undefined, !!previous && !rejected);
        setState('checking');
      }
      setMessage('');
      const hash = location.hash;
      void run(async (signal, live) => {
        if (!live() || location.hash !== hash) return;
        const view = await snapshot(signal);
        if (!live() || location.hash !== hash) return;
        if (!view) discardSearch();
        if (rejected && sameSession(rejected, view))
          throw new Error('Session rejected');
        if (
          prior &&
          sameSession(prior, view) &&
          history.state?.session_epoch === prior.identity.session_epoch
        ) {
          if (protectedUI.current) protectedUI.current.hidden = false;
        } else
          show(view, !!previous && !rejected && sameSession(previous, view));
      });
    },
    [run, show],
  );

  const navigate = useCallback(
    (hash: string) => {
      const view = current.current;
      if (!view) return;
      if (hash !== location.hash)
        history.pushState(
          { session_epoch: view.identity.session_epoch },
          '',
          hash,
        );
      refresh();
    },
    [refresh],
  );

  useEffect(() => {
    if (session && protectedUI.current) {
      protectedUI.current.hidden = false;
      protectedUI.current.querySelector<HTMLElement>('h2')?.focus();
    }
  }, [session, route]);

  useEffect(() => {
    const bus =
      typeof BroadcastChannel === 'function'
        ? new BroadcastChannel(lockName)
        : undefined;
    channel.current = bus;
    const onResume = () => {
      if (!document.hidden && !writing.current) refresh(true);
    };
    const onChange = (event: MessageEvent) => {
      if (event.data === 'changed') refresh();
    };
    const hide = () => {
      credentials.current?.reset();
      if (protectedUI.current) protectedUI.current.hidden = true;
      work.current?.abort();
      work.current = undefined;
      writing.current = false;
      show();
      setState('checking');
    };
    const transition = () => refresh();
    const hashChanged = (e: HashChangeEvent) => {
      if (e.newURL && e.newURL !== location.href) return;
      transition();
    };
    window.addEventListener('pagehide', hide);
    window.addEventListener('pageshow', transition);
    window.addEventListener('popstate', transition);
    window.addEventListener('hashchange', hashChanged);
    bus?.addEventListener('message', onChange);
    window.addEventListener('focus', onResume);
    document.addEventListener('visibilitychange', onResume);
    refresh();
    return () => {
      lifetime.current?.abort();
      window.removeEventListener('pagehide', hide);
      window.removeEventListener('pageshow', transition);
      window.removeEventListener('popstate', transition);
      window.removeEventListener('hashchange', hashChanged);
      window.removeEventListener('focus', onResume);
      document.removeEventListener('visibilitychange', onResume);
      bus?.close();
      channel.current = undefined;
      const controller = work.current;
      work.current = undefined;
      controller?.abort();
    };
  }, [refresh, show]);

  useEffect(() => {
    if (!message) return;
    if (!problem) alert.current?.focus();
    else if (!pending) {
      const input = credentials.current?.elements.namedItem(problem.field);
      if (input instanceof HTMLInputElement) input.focus();
    }
  }, [message, problem, pending]);

  function feedback(field: PasswordField) {
    const invalid = problem?.field === field && !!message;
    return {
      'aria-invalid': invalid || undefined,
      'aria-describedby': invalid
        ? 'password-length password-error'
        : 'password-length',
    };
  }

  function showError(status: number, headers: Headers, fallback: string) {
    const when =
      status === 429 ? retryTime(headers.get('Retry-After')) : undefined;
    setMessage(when ? `再試行できる時刻は ${when} です。` : fallback);
  }

  function signIn(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (writing.current) return;
    const form = event.currentTarget;
    const values = new FormData(form);
    const email = String(values.get('email') ?? '');
    const password = String(values.get('password') ?? '');
    form.reset();
    if ([...password].length < 12 || [...password].length > 128) {
      setMessage('パスワードは12〜128文字で入力してください。');
      return;
    }
    setMessage('');
    void run(async (signal, live) => {
      if (!live()) return;
      const { data, response } = await api.POST('/api/v1/auth/login', {
        signal,
        body: { email, password },
      });
      if (!live()) return;
      if (response.ok || response.status === 409) {
        if (response.ok && (response.status !== 200 || !validIdentity(data)))
          throw new UnconfirmedIdentity();
        if (response.ok) channel.current?.postMessage('changed');
        const view = await snapshot(signal);
        if (live()) {
          if (!view) return signedOut();
          if (response.ok && (!data || !sameIdentity(data, view.identity)))
            throw new UnconfirmedIdentity();
          history.replaceState(
            null,
            '',
            view.identity.must_change_password ? account : dashboard,
          );
          show(view);
        }
      } else {
        showError(
          response.status,
          response.headers,
          'ログインできませんでした。入力を確認してください。',
        );
      }
    }, true);
  }

  function protectedAction(
    ...[path, password]:
      | [path: '/api/v1/auth/logout']
      | [
          path: '/api/v1/auth/change-password',
          password: components['schemas']['ChangePassword'],
        ]
  ) {
    const displayed = current.current;
    if (writing.current || !displayed) return;
    if (path === '/api/v1/auth/logout') {
      show();
      setState('checking');
      discardSearch();
    }
    setMessage('');
    void run(async (signal, live) => {
      const view = await snapshot(signal);
      if (!live()) return;
      if (!view) {
        signedOut();
        setMessage(
          '認証の有効期限切れまたは失効のため、再ログインしてください。',
        );
        return;
      }
      if (!sameSession(displayed, view)) {
        show();
        setState('unavailable');
        setMessage('認証状態が変更されました。状態を再確認してください。');
        return;
      }
      // Use the token bound to the displayed session. A cookie change after
      // validation still fails the server's session-specific token check.
      const headers = { 'X-CSRF-Token': displayed.csrf };
      const result =
        path === '/api/v1/auth/change-password'
          ? await api.POST(path, { signal, headers, body: password })
          : await api.POST('/api/v1/auth/logout', {
              signal,
              headers,
              body: {},
            });
      if (!live()) return;
      if (
        result.response.status === 204 ||
        result.response.status === 401 ||
        result.response.status === 403
      ) {
        discardSearch();
        show();
        channel.current?.postMessage('changed');
        setMessage(
          result.response.status === 204 && path === '/api/v1/auth/logout'
            ? 'ログアウトしました。'
            : result.response.status === 204 &&
                displayed.identity.must_change_password
              ? 'パスワードを変更しました。新しいパスワードで再ログインしてください。'
              : '再ログインしてください。',
        );
        if (result.response.status === 403) {
          setState('unavailable');
          setMessage(
            '認証状態を再確認してください。操作は自動再送されません。',
          );
        }
      } else if (result.response.status >= 500 || result.response.ok) {
        discardSearch();
        show();
        setState('unavailable');
        channel.current?.postMessage('changed');
        setMessage(
          '処理結果を確認できませんでした。再送せず、状態を再確認してください。',
        );
      } else if (path === '/api/v1/auth/logout') {
        setState('unavailable');
        setMessage(
          'ログアウトできたか確認できません。状態を再確認してください。',
        );
      } else {
        if (
          result.response.status === 409 &&
          result.error?.code === 'AUTH_VERSION_LIMIT'
        ) {
          setMessage(
            'パスワードを変更できません。管理者に保守を依頼してください。',
          );
          return;
        }
        if (result.response.status === 422) {
          if (result.error?.code === 'CURRENT_PASSWORD_INVALID') {
            passwordError('current', '現在のパスワードを確認してください。');
            return;
          }
          if (result.error?.code === 'PASSWORD_UNCHANGED') {
            passwordError(
              'next',
              '現在とは異なる新しいパスワードを入力してください。',
            );
            return;
          }
        }
        showError(
          result.response.status,
          result.response.headers,
          '処理に失敗しました。入力を確認してください。',
        );
      }
    }, true);
  }

  function changePassword(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (writing.current) return;
    const values = new FormData(event.currentTarget);
    const current = String(values.get('current') ?? '');
    const next = String(values.get('next') ?? '');
    const confirmation = values.get('confirm');
    event.currentTarget.reset();
    const outside = (value: string) => {
      const length = [...value].length;
      return length < 12 || length > 128;
    };
    if (outside(current))
      return passwordError(
        'current',
        '現在のパスワードは12〜128文字で入力してください。',
      );
    if (outside(next))
      return passwordError(
        'next',
        '新しいパスワードは12〜128文字で入力してください。',
      );
    if (next !== confirmation)
      return passwordError(
        'confirm',
        '新しいパスワードの確認欄が一致しません。',
      );
    setProblem(undefined);
    protectedAction('/api/v1/auth/change-password', {
      current_password: current,
      new_password: next,
    });
  }

  const logout = (
    <button
      type="button"
      disabled={pending}
      onClick={() => protectedAction('/api/v1/auth/logout')}
    >
      ログアウト
    </button>
  );

  return (
    <section aria-label="認証">
      {message && (
        <div
          role="alert"
          id={problem ? 'password-error' : undefined}
          tabIndex={-1}
          ref={alert}
        >
          {message}
        </div>
      )}
      {state === 'checking' && <p>認証状態を確認しています。</p>}
      {state === 'unavailable' && (
        <p>
          再試行では認証状態だけを確認します。{' '}
          <button onClick={() => refresh()}>再試行</button>
        </p>
      )}
      {state === 'signed-out' && (
        <form ref={credentials} className="card login" onSubmit={signIn}>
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
      {state === 'signed-in' && identity && session && (
        <div ref={protectedUI} key={route.generation}>
          {!restricted && (
            <nav aria-label="メイン">
              {' '}
              <a
                href={dashboard}
                aria-current={route.hash === dashboard ? 'page' : undefined}
              >
                ダッシュボード
              </a>
              <a
                href={list}
                aria-current={route.hash.startsWith(list) ? 'page' : undefined}
              >
                資産一覧
              </a>
              <a
                href={loans}
                aria-current={route.hash.startsWith(loans) ? 'page' : undefined}
              >
                貸出履歴
              </a>
              {identity.user.role === 'ADMIN' && (
                <a
                  href={directory}
                  aria-current={management(route.hash) ? 'page' : undefined}
                >
                  ユーザー管理
                </a>
              )}
              <a
                href={account}
                aria-current={route.hash === account ? 'page' : undefined}
              >
                アカウント
              </a>
              <span>
                {identity.user.display_name} ({identity.user.role})
              </span>
              {logout}
            </nav>
          )}
          {restricted || route.hash === account ? (
            <div className="card account">
              {restricted ? (
                <>
                  <h2 tabIndex={-1}>パスワードの変更が必要です</h2>
                  <p>
                    {identity.user.display_name}（{identity.user.email}）
                  </p>
                  <p>
                    「現在のパスワード」に仮パスワードを入力してください。変更が終わるまで業務画面は利用できません。
                  </p>
                  <p>
                    変更後は全端末からログアウトします。新しいパスワードで再ログインしてください。期限が切れた場合は管理者に連絡してください。
                  </p>
                </>
              ) : (
                <>
                  <h2 tabIndex={-1}>アカウント</h2>
                  <p>メールアドレス {identity.user.email}</p>
                  <p>
                    自分のユーザーID（本人UUID）{' '}
                    <code className="uuid">{identity.user.id}</code>
                  </p>
                </>
              )}
              <p>
                セッション有効期限（日本時間）{' '}
                <time dateTime={identity.expires_at}>
                  {new Date(identity.expires_at).toLocaleString('ja-JP', {
                    timeZone: 'Asia/Tokyo',
                  })}
                </time>
              </p>
              <form
                ref={credentials}
                noValidate
                onInput={() => {
                  if (problem) {
                    setProblem(undefined);
                    setMessage('');
                  }
                }}
                onSubmit={changePassword}
                aria-busy={pending}
              >
                <h3>パスワード変更</h3>
                <p id="password-length">
                  12〜128文字で、現在とは異なるパスワードを指定してください。
                </p>
                <label>
                  現在のパスワード
                  <input
                    disabled={pending}
                    name="current"
                    {...feedback('current')}
                    required
                    type="password"
                    autoComplete="current-password"
                  />
                </label>
                <label>
                  新しいパスワード
                  <input
                    disabled={pending}
                    name="next"
                    {...feedback('next')}
                    required
                    type="password"
                    autoComplete="new-password"
                  />
                </label>
                <label>
                  新しいパスワードの確認
                  <input
                    disabled={pending}
                    name="confirm"
                    {...feedback('confirm')}
                    required
                    type="password"
                    autoComplete="new-password"
                  />
                </label>
                <button disabled={pending}>変更する</button>
                <button
                  type="reset"
                  disabled={pending}
                  onClick={() => {
                    setProblem(undefined);
                    setMessage('');
                    credentials.current?.querySelector('input')?.focus();
                  }}
                >
                  入力を取り消す
                </button>
              </form>
              {restricted && logout}
            </div>
          ) : management(route.hash) ? (
            <Users
              access={{ ...route, view: session, navigate, refresh, signedOut }}
              query={query}
              setQuery={setQuery}
              writes={userWrites}
            />
          ) : (
            <Assets
              access={{ ...route, view: session, navigate, refresh, signedOut }}
            />
          )}
        </div>
      )}
    </section>
  );
}
