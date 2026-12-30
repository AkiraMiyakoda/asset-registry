import { useEffect, useState, useRef } from 'react';
import type { FormEvent } from 'react';
import { api } from '../../api/client';
import type { Access } from '../auth/session';
import {
  dashboard,
  list,
  date,
  fields,
  labels,
  listURL,
  statuses,
  routeInfo,
  strip,
  invalid,
  validVersion,
  type Asset,
  type Page,
  type Query,
} from './model';
import { useRequest, errorText } from './useRequest';
import { History, Operations, type Detail } from './Loans';
import { Dashboard } from './Dashboard';
import { AssetForm } from './AssetForm';

export function Status({ value }: { value: Asset['status'] }) {
  return <span className={'badge ' + value}>{statuses[value]}</span>;
}
function Back() {
  return (
    <a className="back" href={list}>
      ← 資産一覧
    </a>
  );
}
function Notice({ text }: { text: string }) {
  return (
    <>
      <Back />
      <h2 tabIndex={-1}>{text}</h2>
    </>
  );
}

export function Assets({ access }: { access: Access }) {
  if (access.hash === dashboard) return <Dashboard access={access} />;
  const route = routeInfo(access.hash);
  const admin = access.view.identity.user.role === 'ADMIN';
  if (route.kind === 'loans')
    return <History access={access} {...route.query} />;
  if (route.kind === 'unknown')
    return <Notice text="ページが見つかりません。" />;
  if (route.kind === 'list')
    return <Listing access={access} query={route.query ?? {}} admin={admin} />;
  if (route.kind !== 'detail' && !admin)
    return <Notice text="この操作は許可されていません。" />;
  if (route.kind === 'new')
    return (
      <>
        <Back />
        <h2 tabIndex={-1}>資産登録</h2>
        <AssetForm access={access} />
      </>
    );
  return (
    <RecordView
      access={access}
      id={route.id}
      edit={route.kind === 'edit'}
      admin={admin}
    />
  );
}

function Listing({
  access,
  query,
  admin,
}: {
  access: Access;
  query: Query;
  admin: boolean;
}) {
  const [page, setPage] = useState<Page>();
  const [error, setError] = useState('');
  const [invalidField, setInvalid] = useState('');
  const request = useRequest(access);
  const retry = () => {
    setError('');
    void request<Page>(
      (signal) =>
        api.GET('/api/v1/assets', {
          signal,
          cache: 'no-store',
          params: { query },
        }),
      setPage,
      (e) => setError(errorText(e)),
    );
  };
  useEffect(retry, [request]);
  function search(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = new FormData(e.currentTarget);
    const q = strip(String(form.get('q'))),
      category = strip(String(form.get('category')));
    const status = String(form.get('status')) as Query['status'];
    const field = invalid(q, 120)
      ? 'q'
      : invalid(category, 80)
        ? 'category'
        : '';
    setInvalid(field);
    if (field) {
      document.getElementById(field)?.focus();
      return;
    }
    access.navigate(
      listURL({ q, category, status, page_size: query.page_size }),
    );
  }
  const move = (n: number) => access.navigate(listURL({ ...query, page: n }));
  const pages = page ? Math.ceil(page.total / page.page_size) : 0;
  return (
    <>
      <div className="bar">
        <h2 tabIndex={-1}>資産一覧</h2>
        {admin && (
          <a className="primary" href={list + '/new'}>
            ＋ 資産登録
          </a>
        )}
      </div>
      <form className="card filters" onSubmit={search} autoComplete="off">
        <label>
          管理番号・資産名
          <input
            type="search"
            name="q"
            id="q"
            placeholder="キーワードで検索"
            defaultValue={query.q ?? ''}
            aria-invalid={invalidField === 'q'}
            aria-describedby={invalidField === 'q' ? 'search-error' : undefined}
          />
        </label>
        <label>
          カテゴリ
          <input
            name="category"
            id="category"
            placeholder="完全一致"
            defaultValue={query.category ?? ''}
            aria-invalid={invalidField === 'category'}
            aria-describedby={
              invalidField === 'category' ? 'search-error' : undefined
            }
          />
        </label>
        <label>
          状態
          <select name="status" defaultValue={query.status ?? ''}>
            <option value="">すべて</option>
            {Object.entries(statuses).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </select>
        </label>
        <button className="primary">検索</button>
        <button type="button" onClick={() => access.navigate(list)}>
          クリア
        </button>
        {invalidField && (
          <span id="search-error" role="alert">
            使用できる文字で{invalidField === 'q' ? 120 : 80}
            文字以内にしてください。
          </span>
        )}
      </form>
      <p className="hint">
        検索条件はブラウザーの履歴に残ります。機密情報は入力しないでください。
      </p>
      {error ? (
        <div role="alert">
          {error} <button onClick={retry}>再試行</button>
        </div>
      ) : !page ? (
        <p aria-live="polite">資産を読み込んでいます…</p>
      ) : (
        <>
          <div className="bar">
            <p aria-live="polite">
              全 <strong>{page.total}</strong> 件 {page.page} / {pages || 1}{' '}
              ページ
            </p>
            <div className="actions">
              <button
                disabled={page.page <= 1}
                onClick={() => move(page.page - 1)}
              >
                前へ
              </button>
              <button
                disabled={page.page >= pages}
                onClick={() => move(page.page + 1)}
              >
                次へ
              </button>
            </div>
          </div>
          {page.items.length === 0 ? (
            <div className="card empty" aria-live="polite">
              {page.page > 1 ? (
                <>
                  指定したページは範囲外です。{' '}
                  <button onClick={() => move(1)}>先頭ページへ</button>
                </>
              ) : query.q || query.category || query.status ? (
                '条件に一致する資産はありません。'
              ) : (
                '資産はまだ登録されていません。'
              )}
            </div>
          ) : (
            <div
              className="table"
              role="region"
              aria-label="資産の検索結果"
              tabIndex={0}
            >
              <table>
                <thead>
                  <tr>
                    {[
                      '管理番号',
                      '資産名',
                      'カテゴリ',
                      '状態',
                      '更新日時（日本時間）',
                    ].map((t) => (
                      <th key={t} scope="col">
                        {t}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {page.items.map((row) => (
                    <tr key={row.id}>
                      <td>
                        <a href={list + '/' + row.id}>{row.asset_code}</a>
                      </td>
                      <td>
                        <a href={list + '/' + row.id}>{row.name}</a>
                      </td>
                      <td>{row.category}</td>
                      <td>
                        <Status value={row.status} />
                      </td>
                      <td>{date(row.updated_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}
    </>
  );
}
function RecordView({
  access,
  id,
  edit,
  admin,
}: {
  access: Access;
  id: string;
  edit: boolean;
  admin: boolean;
}) {
  const [asset, setAsset] = useState<Detail>();
  const feedback = useRef<HTMLParagraphElement>(null);
  const [revision, advance] = useState(0);
  const [notice, setNotice] = useState<{
    text: string;
    check?: boolean;
    pick?: boolean;
    warn?: boolean;
  }>();
  const [error, setError] = useState('');
  const request = useRequest(access);
  function load() {
    setError('');
    setAsset(undefined);
    void request<Detail>(
      (signal) =>
        api.GET('/api/v1/assets/{id}', {
          signal,
          cache: 'no-store',
          params: { path: { id } },
        }),
      (row) => {
        if (!validVersion(row.version) || row.id !== id.toLowerCase())
          setError(
            '資産の版または識別情報を確認できません。再取得してください。',
          );
        else setAsset(row);
      },
      (e) => setError(errorText(e)),
    );
  }
  useEffect(load, [request, id]);
  useEffect(() => {
    feedback.current?.focus();
  }, [notice]);
  return (
    <>
      <Back />
      <div className="bar">
        <h2 tabIndex={-1}>{edit ? '資産編集' : '資産詳細'}</h2>
        {!edit && admin && asset && (
          <a className="primary" href={list + '/' + id + '/edit'}>
            編集
          </a>
        )}
      </div>
      {notice && (
        <p
          ref={feedback}
          tabIndex={-1}
          className="card movement"
          role={notice.warn ? 'alert' : 'status'}
        >
          {notice.text}
        </p>
      )}
      {error ? (
        <div role="alert">
          {error} <button onClick={load}>再取得</button>
        </div>
      ) : !asset ? (
        <p aria-live="polite">資産を読み込んでいます…</p>
      ) : edit ? (
        <AssetForm access={access} asset={asset} />
      ) : (
        <>
          <Operations
            key={revision}
            access={access}
            asset={asset}
            pick={notice?.pick}
            reload={(n) => {
              setNotice(n);
              advance((value) => value + 1);
              load();
            }}
          />
          <section className="card">
            <div className="bar">
              <h3>{asset.name}</h3>
            </div>
            <dl>
              {fields
                .filter((k) => k !== 'name')
                .map((k) => (
                  <div key={k}>
                    <dt>{labels[k]}</dt>
                    <dd>{asset[k] ?? '—'}</dd>
                  </div>
                ))}
              <div>
                <dt>登録日時（日本時間）</dt>
                <dd>{date(asset.created_at)}</dd>
              </div>
              <div>
                <dt>更新日時（日本時間）</dt>
                <dd>{date(asset.updated_at)}</dd>
              </div>
              <div>
                <dt>版</dt>
                <dd>{asset.version}</dd>
              </div>
            </dl>
          </section>
        </>
      )}
      {notice?.check && (
        <History key={revision} access={access} page={1} page_size={20} />
      )}
    </>
  );
}
