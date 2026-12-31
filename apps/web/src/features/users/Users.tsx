import { useEffect, useState } from 'react';
import { api } from '../../api/client';
import type { Access } from '../auth/session';
import { useRequest } from '../assets/useRequest';
import { strip, date } from '../assets/model';
import {
  directory,
  initial,
  uuid,
  validDetail,
  validPage,
  validText,
  explain,
  roleName,
  activeName,
  type Query,
  type Writer,
  type Page,
  type Detail,
} from './model';
import { UserEditor } from './UserEditor';

type Props = {
  access: Access;
  query: Query;
  setQuery: (q: Query) => void;
  writes?: Writer;
};
export function Users(props: Props) {
  const { view, hash } = props.access;
  const id = hash.split('/')[2];
  const allowed =
    view.identity.user.role === 'ADMIN' &&
    view.identity.must_change_password === false;
  return (
    <section className="directory" aria-labelledby="user-heading">
      <div className="bar">
        <h2 tabIndex={-1} id="user-heading">
          ユーザー管理
        </h2>
        {allowed &&
          (hash === directory ? (
            <a className="primary" href={directory + '/new'}>
              新規登録
            </a>
          ) : (
            <a href={directory}>一覧に戻る</a>
          ))}
      </div>
      {allowed && !props.writes && hash === directory && (
        <p className="hint">
          一覧と詳細を参照できます。現在、登録と変更の送信を停止しています。
        </p>
      )}
      {!allowed ? (
        <p role="alert">ユーザー管理は管理者だけが利用できます。</p>
      ) : hash === directory ? (
        <Directory {...props} />
      ) : hash === directory + '/new' ? (
        <UserEditor {...props} action="登録" />
      ) : uuid(id) &&
        (hash === directory + '/' + id ||
          hash === directory + '/' + id + '/edit') ? (
        <RecordView {...props} id={id} edit={hash.endsWith('/edit')} />
      ) : (
        <p role="alert">ユーザー管理のページが見つかりません。</p>
      )}
    </section>
  );
}
function Directory({ access, query, setQuery }: Props) {
  const read = useRequest(access, true);
  const [result, setResult] = useState<Page | string>();
  const [error, setError] = useState('');
  const [reset, clear] = useState(0);
  useEffect(() => {
    void read<Page>(
      (signal) =>
        api.GET('/api/v1/users', {
          signal,
          cache: 'no-store',
          params: { query },
        }),
      (p, response) =>
        setResult(
          response.status === 200 && validPage(p, query)
            ? p
            : '一覧の応答を確認できません。',
        ),
      (e) => setResult(explain(e)),
    );
  }, [query, read]);
  function change(next: Query) {
    setError('');
    setResult(undefined);
    setQuery(next);
  }
  return (
    <>
      <form
        key={reset}
        className="card filters"
        autoComplete="off"
        onSubmit={(e) => {
          e.preventDefault();
          const form = new FormData(e.currentTarget);
          const q = strip(String(form.get('q') ?? ''));
          if (q && !validText(q, 254))
            return setError(
              '検索語は制御文字を除き254文字以内で入力してください。',
            );
          const role = form.get('role'),
            active = form.get('active');
          change({
            ...initial,
            q: q || undefined,
            role: role === 'ADMIN' || role === 'MEMBER' ? role : undefined,
            is_active:
              active === 'true' || active === 'false' ? active : undefined,
          });
        }}
      >
        <label>
          表示名・メールアドレス
          <input
            name="q"
            type="search"
            defaultValue={query.q}
            aria-invalid={!!error}
            aria-describedby={error ? 'search-error' : undefined}
          />
        </label>
        <label>
          ロール
          <select name="role" defaultValue={query.role}>
            <option value="">すべて</option>
            <option value="ADMIN">管理者</option>
            <option value="MEMBER">一般利用者</option>
          </select>
        </label>
        <label>
          状態
          <select name="active" defaultValue={query.is_active}>
            <option value="">すべて</option>
            <option value="true">有効</option>
            <option value="false">無効</option>
          </select>
        </label>
        <button className="primary">検索</button>
        <button
          type="button"
          onClick={() => {
            clear((n) => n + 1);
            change({ ...initial });
          }}
        >
          条件をクリア
        </button>
        {error && (
          <span className="error wide" id="search-error" role="alert">
            {error}
          </span>
        )}
      </form>
      {!result ? (
        <p role="status">一覧を読み込んでいます…</p>
      ) : typeof result === 'string' ? (
        <Retry message={result} retry={() => change({ ...query })} />
      ) : (
        <>
          <div className="bar">
            <p role="status">
              全{result.total}件 ・ {result.page}ページ
            </p>
            <div className="actions">
              <button
                disabled={result.page <= 1}
                onClick={() => change({ ...query, page: result.page - 1 })}
              >
                前へ
              </button>
              <button
                disabled={result.page * result.page_size >= result.total}
                onClick={() => change({ ...query, page: result.page + 1 })}
              >
                次へ
              </button>
            </div>
          </div>
          {result.items.length === 0 ? (
            <div className="card empty">
              {result.total === 0 ? (
                '該当するユーザーはいません。'
              ) : (
                <>
                  ページの範囲外です。
                  <button onClick={() => change({ ...query, page: 1 })}>
                    最初のページへ
                  </button>
                </>
              )}
            </div>
          ) : (
            <ul className="user-list">
              {result.items.map((u) => (
                <li className="card bar" key={u.id}>
                  <div>
                    <a href={directory + '/' + u.id}>{u.display_name}</a>
                    <div>{u.email}</div>
                  </div>
                  <span>
                    {roleName(u.role)} ・ {activeName(u.is_active)}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </>
      )}
    </>
  );
}

function Retry({ message, retry }: { message: string; retry: () => void }) {
  return (
    <div className="card">
      <p role="alert">{message}</p>
      <button onClick={retry}>再読込</button>
    </div>
  );
}
export function Target({ user }: { user: Detail }) {
  return (
    <>
      <strong>{user.display_name}</strong> ・ {user.email}
      <div className="uuid">利用者ID：{user.id}</div>
      <p>
        {roleName(user.role)} ・ {activeName(user.is_active)}
      </p>
    </>
  );
}
export type Action =
  | '登録'
  | '基本情報の更新'
  | 'ロール変更'
  | '無効化'
  | '再有効化'
  | 'パスワード再設定';
function RecordView({
  access,
  id,
  writes,
  edit,
}: Props & { id: string; edit: boolean }) {
  const read = useRequest(access, true);
  const [result, setResult] = useState<Detail | string>();
  const [action, setAction] = useState<Action>();
  const [notice, setNotice] = useState('');
  const [revision, reload] = useState(0);
  const self = access.view.identity.user.id === id;
  useEffect(() => {
    void read<Detail>(
      (signal) =>
        api.GET('/api/v1/users/{id}', {
          signal,
          cache: 'no-store',
          params: { path: { id } },
        }),
      (u, response) =>
        setResult(
          response.status === 200 && validDetail(u, id)
            ? u
            : '詳細の応答を確認できません。',
        ),
      (e) => setResult(explain(e)),
    );
  }, [id, read, revision]);
  function latest(message: string) {
    setNotice(message);
    setAction(undefined);
    setResult(undefined);
    reload((v) => v + 1);
  }
  function back() {
    access.navigate(directory + '/' + id);
  }
  const u = result;
  return (
    <>
      {notice && (
        <p className="card" role="alert">
          {notice}
        </p>
      )}
      {!u ? (
        <p role="status">詳細を読み込んでいます…</p>
      ) : typeof u === 'string' ? (
        <Retry message={u} retry={() => latest(notice)} />
      ) : (edit && u.is_active && !notice) || action ? (
        <UserEditor
          action={action ?? '基本情報の更新'}
          access={access}
          user={u}
          writes={writes}
          latest={latest}
          cancel={() => (edit ? back() : setAction(undefined))}
        />
      ) : (
        <div className="card movement">
          <h3>ユーザー詳細{self ? '（本人）' : ''}</h3>
          <Target user={u} />
          <dl>
            <div>
              <dt>登録日時</dt>
              <dd>{date(u.created_at)}</dd>
            </div>
            <div>
              <dt>更新日時</dt>
              <dd>{date(u.updated_at)}</dd>
            </div>
          </dl>
          {u.is_active && u.must_change_password && (
            <p>本人によるパスワード変更が必要です。</p>
          )}
          {self && (
            <p>
              本人は表示名のみ編集できます。パスワード変更は
              <a href="#/account">アカウント</a>で行ってください。
            </p>
          )}
          {u.temporary_issue === 'blocked' && !self && (
            <p>
              仮パスワードを再発行できません。
              {u.is_active && u.must_change_password
                ? '本人が期限内に変更できない場合は保守担当へ案内してください。'
                : u.is_active
                  ? '復旧が必要な場合は保守担当へ案内してください。'
                  : '通常の再有効化はできません。保守担当へ案内してください。'}
            </p>
          )}
          {u.is_active &&
            !self &&
            (u.terminal_on_disable || u.disable_blocks_reactivation) && (
              <p className="error">
                このユーザーを無効化すると通常の手順では再有効化できません。
              </p>
            )}
          <div className="actions">
            {u.is_active && (
              <button
                onClick={() => access.navigate(directory + '/' + id + '/edit')}
              >
                基本情報を編集
              </button>
            )}
            {!self &&
              (u.is_active ? (
                <>
                  {u.must_change_password && u.role === 'MEMBER' ? (
                    <p>管理者への昇格は本人のパスワード変更後に行えます。</p>
                  ) : (
                    <button onClick={() => setAction('ロール変更')}>
                      ロール変更
                    </button>
                  )}
                  {u.temporary_issue !== 'blocked' && (
                    <button onClick={() => setAction('パスワード再設定')}>
                      パスワード再設定
                    </button>
                  )}
                  <button
                    className="danger"
                    onClick={() => setAction('無効化')}
                  >
                    無効化
                  </button>
                </>
              ) : (
                u.temporary_issue !== 'blocked' && (
                  <button onClick={() => setAction('再有効化')}>
                    再有効化
                  </button>
                )
              ))}
          </div>
        </div>
      )}
    </>
  );
}
