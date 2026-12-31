import { useLayoutEffect, useRef, useState } from 'react';
import type { components } from '../../api/generated/schema';
import type { Access } from '../auth/session';
import { invalid, strip } from '../assets/model';
import { useRequest, type Failure } from '../assets/useRequest';
import {
  canonicalEmail,
  roleName,
  directory,
  initial,
  explain,
  validDetail,
  validText,
  uuid,
  type Detail,
  type Query,
  type Writer,
} from './model';
import type { Action } from './Users';

type Props = {
  action: Action;
  user?: Detail;
  access: Access;
  writes?: Writer;
  cancel?: () => void;
  latest?: (message: string) => void;
  setQuery?: (q: Query) => void;
};
type Fields = { display_name: string; email: string; role: Detail['role'] };
const labels = {
  display_name: '表示名',
  email: 'メールアドレス',
  temporary: '仮パスワード',
  repeat: '仮パスワード（確認）',
};
type Issues = Partial<Record<keyof typeof labels, string>>;
const field = (form: HTMLFormElement, name: string) =>
  (form.elements.namedItem(name) as HTMLInputElement | null)?.value ?? '';
function erase(form: HTMLFormElement | null) {
  if (form)
    for (const input of form.querySelectorAll('input[type=password]'))
      if (input instanceof HTMLInputElement) input.value = '';
}
// Only the isolated mock harness supplies a writer. The application has no default write transport.
function submitChange(
  writer: Writer,
  signal: AbortSignal,
  access: Access,
  action: Action,
  data: Fields,
  secret: string,
  user?: Detail,
) {
  const headers = { 'X-CSRF-Token': access.view.csrf };
  if (!user)
    return writer.POST('/api/v1/users', {
      headers,
      signal,
      body: { ...data, initial_password: secret },
    });
  const params = { path: { id: user.id } };
  const { edit_token, display_name, email, terminal_on_disable } = user;
  const last =
    user.temporary_issue === 'last'
      ? { confirm_last_temporary: true as const }
      : {};
  if (action === 'パスワード再設定')
    return writer.POST('/api/v1/users/{id}/reset-password', {
      headers,
      signal,
      params,
      body: { edit_token, temporary_password: secret, ...last },
    });
  function patch(): components['schemas']['UserPatch'] {
    switch (action) {
      case 'ロール変更':
        return { edit_token, role: data.role };
      case '無効化':
        return {
          edit_token,
          is_active: false,
          ...(terminal_on_disable ? { confirm_terminal: true } : {}),
        };
      case '再有効化':
        return {
          edit_token,
          is_active: true,
          temporary_password: secret,
          ...last,
        };
      default:
        if (data.email === email)
          return { edit_token, display_name: data.display_name };
        if (data.display_name === display_name)
          return { edit_token, email: data.email };
        return {
          edit_token,
          email: data.email,
          display_name: data.display_name,
        };
    }
  }
  return writer.PATCH('/api/v1/users/{id}', {
    headers,
    signal,
    params,
    body: patch(),
  });
}

function Confirm({
  close,
  send,
  action,
  data,
  user,
  issue,
}: {
  close: () => void;
  send: () => void;
  action: Action;
  data: Fields;
  user?: Detail;
  issue: boolean;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const cancel = useRef<HTMLButtonElement>(null);
  const [accepted, accept] = useState(false);
  const last = issue && user?.temporary_issue === 'last';
  const disable = action === '無効化';
  const terminal = disable && user?.terminal_on_disable;
  const permanent = disable && user?.disable_blocks_reactivation;
  const warning =
    last ||
    terminal ||
    permanent ||
    (action === '再有効化' && user?.role === 'ADMIN');
  useLayoutEffect(() => {
    const el = dialog.current!;
    el.showModal();
    cancel.current?.focus();
    return () => el.close();
  }, []);
  return (
    <dialog
      ref={dialog}
      aria-labelledby="confirmation"
      onCancel={(e) => {
        e.preventDefault();
        close();
      }}
    >
      <h3 id="confirmation">{action}の確認</h3>
      {user && <p className="uuid">対象ID：{user.id}</p>}
      <p>
        {user &&
          data.display_name !== user.display_name &&
          user.display_name + ' → '}
        {data.display_name}
      </p>
      <p>
        {user && data.email !== user.email && user.email + ' → '}
        {data.email}
      </p>
      <p>
        {user && user.role !== data.role && roleName(user.role) + ' → '}
        {roleName(data.role)}
      </p>
      {action === '基本情報の更新' && data.email === user?.email ? (
        <p>表示名の変更ではログイン状態を維持します。</p>
      ) : (
        user && <p>対象ユーザーの全端末のセッションが失効します。</p>
      )}
      {disable && !terminal && !permanent && (
        <p>
          無効にするとログインできません。再有効化には新しい仮パスワードが必要で、一般利用者として復帰します。
        </p>
      )}
      {terminal && (
        <p className="error">
          認証版が終端に達します。この操作は取り消せません。無効化後は再有効化できません。通常の操作で認証を復旧することもできません。
        </p>
      )}
      {permanent && !terminal && (
        <p className="error">
          認証版の残りが不足するため、無効化後は再有効化できません。
        </p>
      )}
      {action === '再有効化' && (
        <p>元の資格は復活しません。一般利用者として再有効化します。</p>
      )}
      {issue && (
        <p>
          仮パスワードの有効期限は発行から24時間です。安全な別経路で本人に渡してください。本人変更後に再ログインが必要です。
        </p>
      )}
      {last && (
        <p className="error">
          最後の発行です。再発行できません。未達・紛失・期限切れで本人変更できない場合は保守対応が必要です。
        </p>
      )}
      {warning && (
        <label>
          <input
            type="checkbox"
            checked={accepted}
            onChange={(e) => accept(e.target.checked)}
          />
          対象と警告内容を確認しました
        </label>
      )}
      <div className="actions">
        <button ref={cancel} onClick={close}>
          取消
        </button>
        <button
          className={disable ? 'danger' : 'primary'}
          disabled={!!warning && !accepted}
          onClick={send}
        >
          {action}を確定
        </button>
      </div>
    </dialog>
  );
}

export function UserEditor({
  user,
  action,
  access,
  writes,
  cancel,
  latest,
  setQuery,
}: Props) {
  const request = useRequest(access, true);
  const form = useRef<HTMLFormElement>(null);
  const review = useRef<HTMLButtonElement>(null);
  const busy = useRef(false);
  const [pending, setPending] = useState(false);
  const [preview, setPreview] = useState<Fields>();
  const [errors, setErrors] = useState<Issues>({});
  const [message, setMessage] = useState('');
  const [lookup, setLookup] = useState('');
  const self = user?.id === access.view.identity.user.id;
  const profile = action === '基本情報の更新' || action === '登録';
  const issue =
    action === '登録' || action === '再有効化' || action === 'パスワード再設定';
  useLayoutEffect(() => {
    const el = form.current;
    const clear = () => erase(el);
    access.signal.addEventListener('abort', clear);
    // Native modal dialogs are rendered above their hidden ancestor.
    const conceal = () => {
      if (document.hidden) {
        clear();
        setPreview(undefined);
      }
    };
    document.addEventListener('visibilitychange', conceal);
    return () => {
      access.signal.removeEventListener('abort', clear);
      document.removeEventListener('visibilitychange', conceal);
      clear();
    };
  }, [access.signal]);
  function check() {
    const el = form.current!;
    const display_name = profile
      ? strip(field(el, 'display_name'))
      : user!.display_name;
    const email =
      self || !profile
        ? user!.email
        : (canonicalEmail(field(el, 'email')) ?? '');
    const role =
      action === '再有効化'
        ? 'MEMBER'
        : action === 'ロール変更'
          ? user?.role === 'ADMIN'
            ? 'MEMBER'
            : 'ADMIN'
          : (user?.role ??
            (field(el, 'role') === 'ADMIN' ? 'ADMIN' : 'MEMBER'));
    const issues: Issues = {};
    if (profile && !validText(display_name, 80))
      issues.display_name =
        '表示名を1〜80文字で入力してください。制御文字は使えません。';
    if (profile && !self && !email)
      issues.email = '有効なメールアドレスを254文字以内で入力してください。';
    if (issue) {
      const password = field(el, 'temporary');
      if ([...password].length < 12 || invalid(password, 128))
        issues.temporary = '仮パスワードは12〜128文字で入力してください。';
      if (password !== field(el, 'repeat'))
        issues.repeat = '仮パスワードが一致しません。';
    }
    setErrors(issues);
    setMessage('');
    const first = Object.keys(issues)[0];
    if (first) {
      erase(el);
      el.querySelector<HTMLInputElement>('input[name=' + first + ']')?.focus();
      return;
    }
    if (
      profile &&
      user &&
      user.display_name === display_name &&
      email === user.email
    )
      return setMessage('変更された項目がありません。');
    setPreview({ display_name, email, role });
  }
  function finish(text: string) {
    if (latest) latest(text);
    else {
      setLookup(preview?.email ?? '');
      setMessage(text);
    }
  }
  function send() {
    if (!writes || !preview || busy.current || access.signal.aborted) return;
    busy.current = true;
    setPending(true);
    const secret = field(form.current!, 'temporary');
    if (
      issue &&
      ([...secret].length < 12 ||
        invalid(secret, 128) ||
        secret !== field(form.current!, 'repeat'))
    ) {
      erase(form.current);
      setPreview(undefined);
      setPending(false);
      busy.current = false;
      setMessage('仮パスワードをもう一度入力してください。');
      return;
    }
    erase(form.current);
    setPreview(undefined);
    const unknown = (id?: string) =>
      finish(
        '結果を確認できません。自動再送は行いません。' +
          (user
            ? '最新の詳細を照会します。'
            : '登録先メールで一覧を検索してください。') +
          (issue ? '仮パスワードは照会できません。' : '') +
          '現在の情報だけで成否を判断せず、管理者へお問い合わせください。' +
          (uuid(id) ? ' 要求ID：' + id : ''),
      );
    void request<Detail>(
      (signal) =>
        submitChange(writes, signal, access, action, preview, secret, user),
      (u, response) => {
        if (
          response.status !== (user ? 200 : 201) ||
          !validDetail(u, user?.id) ||
          u.display_name !== preview.display_name ||
          u.email !== preview.email ||
          u.role !== preview.role ||
          u.is_active !== (action !== '無効化') ||
          (issue && !u.must_change_password) ||
          (!issue &&
            user &&
            u.must_change_password !== user.must_change_password) ||
          (user && user.edit_token === u.edit_token)
        )
          return unknown(response.headers.get('x-request-id') ?? undefined);
        if (self || !user) access.navigate(directory + '/' + u.id);
        else finish(action + 'が完了しました。');
      },
      (error: Failure) => {
        if (
          error.status === 0 ||
          error.status >= 500 ||
          (error.status >= 200 && error.status < 300)
        )
          return unknown(error.requestId);
        if (user && (error.status === 409 || error.status === 404))
          return finish(explain(error));
        busy.current = false;
        setPending(false);
        setMessage(
          explain(error) +
            (uuid(error.requestId) ? ' 要求ID：' + error.requestId : ''),
        );
        if (error.status === 422 || error.code === 'EMAIL_EXISTS') {
          const issues: Issues = {};
          for (const key of Object.keys(labels) as (keyof typeof labels)[]) {
            const name =
              key === 'temporary'
                ? user
                  ? 'temporary_password'
                  : 'initial_password'
                : key;
            if (
              Array.isArray(error.fields?.[name]) ||
              (key === 'email' && error.code === 'EMAIL_EXISTS')
            )
              issues[key] = labels[key] + 'を確認してください。';
          }
          setErrors(issues);
        }
      },
    );
  }
  function input(name: keyof typeof labels, value = '', type = 'text') {
    return (
      <label>
        {labels[name]}
        <input
          name={name}
          type={type}
          autoComplete={type === 'password' ? 'new-password' : 'off'}
          required
          defaultValue={value}
          aria-invalid={!!errors[name]}
          aria-describedby={errors[name] ? name + '-error' : undefined}
        />
        {errors[name] && (
          <small role="alert" className="error" id={name + '-error'}>
            {errors[name]}
          </small>
        )}
      </label>
    );
  }
  return (
    <div className="card editor">
      <h3>{action}</h3>
      {user && (
        <div>
          {user.display_name} ・ {user.email}
          <p className="uuid">利用者ID：{user.id}</p>
        </div>
      )}
      {!writes && (
        <p className="hint">
          現在、管理操作の送信を停止しています。仮パスワードは入力できません。
        </p>
      )}
      {message && (
        <p role="alert" className="error">
          {message}
        </p>
      )}
      {lookup ? (
        <button
          onClick={() => {
            setQuery?.({ ...initial, q: lookup });
            access.navigate(directory);
          }}
        >
          登録先メールで検索
        </button>
      ) : (
        <form
          autoComplete="off"
          ref={form}
          noValidate
          onSubmit={(e) => {
            e.preventDefault();
            if (writes && !busy.current && !preview) check();
          }}
        >
          <fieldset disabled={pending || !!preview} className="formgrid">
            {profile && input('display_name', user?.display_name)}
            {profile && !self && input('email', user?.email, 'email')}
            {!user && (
              <label>
                登録ロール
                <select name="role" defaultValue="MEMBER">
                  <option value="MEMBER">一般利用者</option>
                  <option value="ADMIN">管理者</option>
                </select>
              </label>
            )}
            {action === 'ロール変更' && (
              <p>
                {roleName(user!.role)} →{' '}
                {roleName(user!.role === 'ADMIN' ? 'MEMBER' : 'ADMIN')}
              </p>
            )}
            {issue && (
              <>
                <p className="wide">
                  管理者がランダムな仮パスワードを指定してください。発行後24時間以内に本人による変更が必要です。
                </p>
                <fieldset className="formgrid wide" disabled={!writes}>
                  {input('temporary', '', 'password')}
                  {input('repeat', '', 'password')}
                </fieldset>
              </>
            )}
          </fieldset>
          <div className="actions">
            <button
              ref={review}
              className="primary"
              disabled={pending || !writes}
            >
              内容を確認
            </button>
            <button
              type="button"
              disabled={pending}
              onClick={() => {
                erase(form.current);
                if (cancel) cancel();
                else access.navigate(directory);
              }}
            >
              キャンセル
            </button>
          </div>
          {pending && <p role="status">処理中です…</p>}
        </form>
      )}
      {preview && (
        <Confirm
          user={user}
          action={action}
          data={preview}
          issue={issue}
          close={() => {
            erase(form.current);
            setPreview(undefined);
            review.current?.focus();
          }}
          send={send}
        />
      )}
    </div>
  );
}
