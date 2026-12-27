import { useEffect, useState } from 'react';
import { api } from '../../api/client';
import type { components } from '../../api/generated/schema';
import type { Access } from '../auth/session';
import { statuses, list, listURL } from './model';
import { errorText, useRequest } from './useRequest';

type Summary = components['schemas']['DashboardResponse'];
const states = Object.keys(statuses) as (keyof Summary['by_status'])[];

export function Dashboard({ access }: { access: Access }) {
  const [summary, setSummary] = useState<Summary>();
  const [error, setError] = useState('');
  const request = useRequest(access);
  function load() {
    setError('');
    void request<Summary>(
      (signal) => api.GET('/api/v1/dashboard', { signal, cache: 'no-store' }),
      setSummary,
      (failure) => setError(errorText(failure)),
    );
  }
  useEffect(load, [request]);
  return (
    <>
      <h2 tabIndex={-1}>ダッシュボード</h2>
      {error ? (
        <div role="alert">
          {error} <button onClick={load}>再試行</button>
        </div>
      ) : !summary ? (
        <p aria-live="polite">資産件数を読み込んでいます…</p>
      ) : (
        <section
          className="overview"
          aria-label="資産の集計"
          aria-live="polite"
        >
          <button
            className="summary-total"
            onClick={() => access.navigate(list)}
          >
            <span>資産総数</span>
            <strong>
              {summary.total.toLocaleString('ja-JP')}
              <small>件</small>
            </strong>
            <span>
              すべての資産を見る <span aria-hidden="true">→</span>
            </span>
          </button>
          <h3>状態別の内訳</h3>
          <div className="counts">
            {states.map((status) => (
              <button
                key={status}
                className="card"
                onClick={() =>
                  access.navigate(listURL({ status, page: 1, page_size: 20 }))
                }
              >
                <span className={'badge ' + status}>{statuses[status]}</span>
                <strong>
                  {summary.by_status[status].toLocaleString('ja-JP')}
                  <small>件</small>
                </strong>
                <span>
                  一覧を見る <span aria-hidden="true">→</span>
                </span>
              </button>
            ))}
          </div>
          {summary.total === 0 && <p>資産はまだ登録されていません。</p>}
        </section>
      )}
    </>
  );
}
