import { useState, useEffect, useRef } from 'react';
import type { components } from '../../api/generated/schema';
import { api } from '../../api/client';
import type { Access } from '../auth/session';
import {
  date,
  invalid,
  list,
  loans,
  strip,
  statuses,
  validVersion,
} from './model';
import { errorText, useRequest, type Failure } from './useRequest';

type S = components['schemas'];
export type Detail = S['AssetDetail'];
type Borrower = S['Borrower'];
type Records = S['Page_AdminHistory_'] | S['Page_MemberHistory_'];
type Paging = { page: number; page_size: number };

function Pager({
  data,
  move,
}: {
  data: Paging & { total: number };
  move: (n: number) => void;
}) {
  const { page, page_size, total } = data;
  const pages = Math.max(1, Math.ceil(total / page_size));
  return (
    <div className="bar">
      <p role="status">
        全 {total} 件 ｜ {page} / {pages} ページ
      </p>
      {page > pages ? (
        <div>
          指定したページは範囲外です。
          <button onClick={() => move(1)}>先頭ページへ</button>
        </div>
      ) : (
        <div className="actions">
          <button disabled={page <= 1} onClick={() => move(page - 1)}>
            前へ
          </button>
          <button disabled={page >= pages} onClick={() => move(page + 1)}>
            次へ
          </button>
        </div>
      )}
    </div>
  );
}

export function History({
  access,
  page,
  page_size,
}: { access: Access } & Paging) {
  const request = useRequest(access);
  const admin = access.view.identity.user.role === 'ADMIN';
  const [rows, setRows] = useState<Records>();
  const [error, setError] = useState('');
  function read() {
    setError('');
    void request<Records>(
      (signal) =>
        api.GET('/api/v1/loans', {
          signal,
          cache: 'no-store',
          params: { query: { page, page_size } },
        }),
      (data) => {
        if (
          data.items.some((r) =>
            admin
              ? typeof r.borrower !== 'object' || !r.borrower
              : r.borrower !== 'SELF',
          )
        )
          setError('履歴の表示範囲を確認できません。');
        else setRows(data);
      },
      (e) => setError(errorText(e)),
    );
  }
  useEffect(read, [request, page, page_size]);
  return (
    <section>
      <h2 tabIndex={-1}>{admin ? '全員' : '自分'}の貸出履歴</h2>
      {error ? (
        <p role="alert">
          {error} <button onClick={read}>再試行</button>
        </p>
      ) : !rows ? (
        <p role="status">履歴を読み込んでいます…</p>
      ) : (
        <>
          <div className="bar">
            <label className="history-size">
              1ページの件数
              <select
                value={page_size}
                onChange={(e) =>
                  access.navigate(loans + '?page=1&page_size=' + e.target.value)
                }
              >
                {[...new Set([1, 10, 20, 50, 100, page_size])]
                  .sort((a, b) => a - b)
                  .map((size) => (
                    <option key={size}>{size}</option>
                  ))}
              </select>
            </label>
            <Pager
              data={rows}
              move={(n) =>
                access.navigate(
                  loans + '?page=' + n + '&page_size=' + page_size,
                )
              }
            />
          </div>
          {!rows.total && page === 1 && (
            <p className="card" role="status">
              貸出履歴はありません。
            </p>
          )}
          {rows.items.map((r) => (
            <article key={r.id} className="card movement">
              <div className="bar">
                <h3>
                  <a href={list + '/' + r.asset.id}>
                    {r.asset.asset_code} {r.asset.name}
                  </a>
                </h3>
                <span
                  className={
                    'badge ' + (r.returned_at ? 'AVAILABLE' : 'ON_LOAN')
                  }
                >
                  {r.returned_at ? '返却済み' : '貸出中'}
                </span>
              </div>
              <p>
                貸出先：
                {admin && r.borrower !== 'SELF' ? (
                  <Person user={r.borrower} />
                ) : (
                  '本人'
                )}
              </p>
              <div className="actions">
                <span>貸出（日本時間） {date(r.checked_out_at)}</span>
                <span>
                  返却（日本時間） {r.returned_at ? date(r.returned_at) : '—'}
                </span>
              </div>
            </article>
          ))}
        </>
      )}
    </section>
  );
}
function Person({ user }: { user: Borrower }) {
  return (
    <span>
      {user.display_name} <code className="uuid">{user.id}</code>
    </span>
  );
}

function Candidates({
  access,
  select,
}: {
  access: Access;
  select: (user: Borrower) => void;
}) {
  const request = useRequest(access);
  const [rows, setRows] = useState<S['Page_Borrower_']>();
  const [error, setError] = useState('');
  const search = useRef<HTMLInputElement>(null);
  useEffect(() => search.current?.focus(), []);
  const [query, setQuery] = useState({ page: 1, page_size: 10, q: '' });
  function read() {
    setError('');
    setRows(undefined);
    void request<S['Page_Borrower_']>(
      (signal) =>
        api.GET('/api/v1/borrowers', {
          signal,
          cache: 'no-store',
          params: { query: { ...query, q: query.q || undefined } },
        }),
      setRows,
      (e) => setError(errorText(e)),
    );
  }
  useEffect(read, [request, query]);
  return (
    <>
      <p>
        本人の「アカウント」にある「自分のユーザーID」と照合してください。他の項目の提示は不要です。同名の場合も表示名や順番だけで判断せず、本人と照合できない場合は貸出を中止してください。
      </p>
      <form
        autoComplete="off"
        className="actions"
        onSubmit={(e) => {
          e.preventDefault();
          const form = new FormData(e.currentTarget);
          const q = strip(String(form.get('q')));
          if (invalid(q, 80)) {
            setError('表示名は80文字以内で入力してください。');
            return;
          }
          setQuery({ q, page: 1, page_size: Number(form.get('size')) });
        }}
      >
        <label>
          表示名
          <input ref={search} name="q" type="search" />
        </label>
        <label>
          表示件数
          <select name="size" defaultValue="10">
            {[1, 10, 20, 50].map((n) => (
              <option key={n}>{n}</option>
            ))}
          </select>
        </label>
        <button>候補を検索</button>
      </form>
      {error ? (
        <p role="alert">
          {error} <button onClick={read}>再試行</button>
        </p>
      ) : !rows ? (
        <p role="status">候補を読み込んでいます…</p>
      ) : (
        <>
          <Pager data={rows} move={(page) => setQuery({ ...query, page })} />
          {!rows.total && <p role="status">該当する候補がありません。</p>}
          {rows.items.map((user) => (
            <button
              className="candidate"
              key={user.id}
              onClick={() => select(user)}
            >
              <Person user={user} /> を選択
            </button>
          ))}
        </>
      )}
    </>
  );
}

const actions = {
  checkout: ['貸出', 'ON_LOAN'],
  return: ['返却', 'AVAILABLE'],
  'start-maintenance': ['メンテナンス開始', 'MAINTENANCE'],
  'end-maintenance': ['メンテナンス終了', 'AVAILABLE'],
  retire: ['除籍', 'RETIRED'],
} as const;
type Action = keyof typeof actions;
function allowed(asset: Detail, admin: boolean): Action[] {
  switch (asset.status) {
    case 'AVAILABLE':
      return admin ? ['checkout', 'start-maintenance', 'retire'] : ['checkout'];
    case 'MAINTENANCE':
      return admin ? ['end-maintenance', 'retire'] : [];
    case 'ON_LOAN':
      return asset.current_loan &&
        (admin ||
          ('is_mine' in asset.current_loan &&
            asset.current_loan.is_mine === true))
        ? ['return']
        : [];
    default:
      return [];
  }
}
// OpenAPI date-time with a calendar date and seconds representable by the API.
// Never let Date.parse normalize a missing zone or an impossible date.
export function validStateTime(value: unknown): boolean {
  if (typeof value !== 'string') return false;
  const match =
    /^(\d{4})-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])[Tt](?:[01]\d|2[0-3]):[0-5]\d:[0-5]\d(?:\.\d+)?(?:[Zz]|[+-](?:[01]\d|2[0-3]):[0-5]\d)$/.exec(
      value,
    );
  if (!match) return false;
  const year = Number(match[1]),
    month = Number(match[2]),
    day = Number(match[3]);
  const leap = year % 4 === 0 && (year % 100 !== 0 || year % 400 === 0);
  const lastDay =
    month === 2 ? (leap ? 29 : 28) : [4, 6, 9, 11].includes(month) ? 30 : 31;
  return year > 0 && day <= lastDay;
}

function investigation(id?: string) {
  return id && /^[a-f\d]{8}-(?:[a-f\d]{4}-){3}[a-f\d]{12}$/i.test(id)
    ? ' 調査用要求ID ' + id
    : '';
}
export function Operations({
  access,
  asset,
  pick,
  reload,
}: {
  access: Access;
  asset: Detail;
  pick?: boolean;
  reload: (n: {
    text: string;
    warn?: boolean;
    check?: boolean;
    pick?: boolean;
  }) => void;
}) {
  const { user } = access.view.identity;
  const admin = user.role === 'ADMIN';
  const options = allowed(asset, admin);
  const { id, version, current_loan: loan } = asset;
  const [action, choose] = useState<Action | undefined>(
    pick && admin && options.includes('checkout') ? 'checkout' : undefined,
  );
  const [selected, select] = useState<Borrower>();
  const [pending, setPending] = useState(false);
  const sending = useRef(false);
  const write = useRequest(access);
  const cancel = useRef<HTMLButtonElement>(null);
  const source = useRef<HTMLButtonElement | null>(null);
  useEffect(() => {
    if (action && !(action === 'checkout' && admin && !selected))
      cancel.current?.focus();
    else if (!action) source.current?.focus();
  }, [action, selected, admin]);
  const picking = action === 'checkout' && admin && !selected;
  function submit() {
    if (sending.current || !action || !options.includes(action) || picking)
      return;
    sending.current = true;
    setPending(true);
    const op = action;
    let trace: string | undefined;
    const body = {
      version,
      ...(op === 'checkout' && admin ? { borrower_id: selected!.id } : {}),
    };
    function failed(e: Failure) {
      const unknown = e.status < 400 || e.status >= 500;
      const conflict = e.status === 409;
      const check = unknown && (op === 'checkout' || op === 'return');
      const text = unknown
        ? '結果を確認できません。現在の状態と版' +
          (check ? '、貸出履歴' : '') +
          'を確認してください。後続の操作もあり得るため、今回の成否は断定できません。' +
          investigation(trace ?? e.requestId)
        : conflict && e.code !== 'ASSET_VERSION_LIMIT'
          ? '資産または貸出先の状況が変わりました。最新の情報を確認し、操作を選び直してください。'
          : errorText(e);
      reload({
        text,
        check,
        warn: true,
        pick:
          conflict &&
          admin &&
          op === 'checkout' &&
          e.code !== 'ASSET_VERSION_LIMIT',
      });
    }
    void write<S['StateResult']>(
      (signal) =>
        api.POST(`/api/v1/assets/{id}/${op}`, {
          params: { path: { id } },
          signal,
          headers: { 'X-CSRF-Token': access.view.csrf },
          // Keep only the correlation ID if JSON parsing fails.
          fetch: async (request) => {
            const response = await globalThis.fetch(request);
            trace = response.headers.get('x-request-id') ?? undefined;
            return response;
          },
          body,
        }),
      (result, response) => {
        if (
          response.status !== 200 ||
          result.id !== id ||
          result.status !== actions[op][1] ||
          !validVersion(result.version) ||
          result.version !== version + 1 ||
          !validStateTime(result.updated_at)
        )
          return failed({
            status: 0,
            requestId: response.headers.get('x-request-id') ?? undefined,
          });
        reload({ text: actions[op][0] + 'が完了しました。' });
      },
      failed,
    );
  }
  return (
    <section className="card movement">
      <div className="bar">
        <h3>
          {action
            ? picking
              ? '貸出先を選択'
              : actions[action][0] + 'の確認'
            : '貸出・状態管理'}
        </h3>
        <span className={'badge ' + asset.status}>
          {statuses[asset.status]}
        </span>
      </div>
      {asset.status === 'ON_LOAN' &&
        loan &&
        (admin && 'borrower' in loan ? (
          <p>
            貸出先：
            <Person user={loan.borrower} />
            貸出（日本時間） {date(loan.checked_out_at)}
          </p>
        ) : !admin && 'is_mine' in loan && loan.is_mine ? (
          <p>本人に貸出中</p>
        ) : null)}
      <div hidden={!!action}>
        <div className="actions">
          {options.map((op) => {
            const limit =
              version >=
              Number.MAX_SAFE_INTEGER -
                Number(op === 'checkout' || op === 'start-maintenance');
            return (
              <button
                className={
                  op === 'retire'
                    ? 'danger'
                    : op === options[0]
                      ? 'primary'
                      : ''
                }
                key={op}
                disabled={limit}
                onClick={(e) => {
                  source.current = e.currentTarget;
                  choose(op);
                }}
              >
                {op === 'checkout' && !admin
                  ? '自分に貸し出す'
                  : actions[op][0]}
              </button>
            );
          })}
        </div>
        {!!options.length &&
          version >=
            Number.MAX_SAFE_INTEGER -
              (asset.status === 'AVAILABLE' ? 1 : 0) && (
            <p>
              版の上限または終了用の版予約により、一部の操作は利用できません。
            </p>
          )}
      </div>
      {action && (
        <>
          <p>
            {asset.asset_code} {asset.name}（版 {version}）
          </p>
          {action === 'retire' && (
            <p className="danger">除籍すると復元できません。</p>
          )}
          {picking ? (
            <Candidates access={access} select={select} />
          ) : (
            action === 'checkout' && (
              <p>
                貸出先：
                <Person user={selected ?? user} />
                {admin &&
                  ' 本人UUIDと一致することを確認し、本人と照合できない場合は貸出を中止してください。'}
              </p>
            )
          )}
          <div className="actions">
            <button
              ref={cancel}
              disabled={pending}
              onClick={() => {
                if (!selected) choose(undefined);
                select(undefined);
              }}
            >
              取消
            </button>
            {!picking && (
              <button className="primary" disabled={pending} onClick={submit}>
                {actions[action][0]}を確定
              </button>
            )}
          </div>
          {pending && <p role="status">送信しています…</p>}
        </>
      )}
    </section>
  );
}
