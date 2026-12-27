import { useEffect, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { api } from '../../api/client';
import type { Access } from '../auth/session';
import {
  changes,
  normalize,
  fields,
  labels,
  limits,
  list,
  listURL,
  statuses,
  validate,
  validVersion,
  type Asset,
  type Field,
} from './model';
import { useRequest, errorText, type Failure } from './useRequest';

type Values = Record<Field, string>;
function valuesOf(row?: Asset): Values {
  return Object.fromEntries(fields.map((k) => [k, row?.[k] ?? ''])) as Values;
}
function comparison(value: string | null) {
  return value === null ? <em>未設定</em> : <>「{value}」</>;
}

export function AssetForm({
  access,
  asset,
}: {
  access: Access;
  asset?: Asset;
}) {
  const [base, setBase] = useState(asset);
  const [values, setValues] = useState(() => valuesOf(asset));
  const [errors, setErrors] = useState<Partial<Values>>({});
  const [message, setMessage] = useState('');
  const [mode, setMode] = useState<
    'ready' | 'conflict' | 'unknown' | 'blocked'
  >('ready');
  const [latest, setLatest] = useState<Asset>();
  const [busy, setBusy] = useState(false);
  const sending = useRef(false);
  const alert = useRef<HTMLDivElement>(null);
  const request = useRequest(access);
  const back = base ? list + '/' + base.id : list;
  useEffect(() => {
    const invalid = fields.find((k) => errors[k]);
    if (invalid) document.getElementById('field-' + invalid)?.focus();
    else if (message) alert.current?.focus();
  }, [errors, message]);
  function finish() {
    sending.current = false;
    setBusy(false);
  }
  function failed(error: Failure) {
    finish();
    if (error.code === 'ASSET_CODE_EXISTS') {
      setErrors({ asset_code: 'この管理番号は登録済みです。' });
      return;
    }
    if (error.code === 'ASSET_VERSION_CONFLICT' && base) {
      setMode('conflict');
      setMessage(
        '別の更新がありました。最新の内容を取得し、入力内容と比較してください。',
      );
      return;
    }
    if (error.status === 0 || error.status >= 500) {
      setMode('unknown');
      setMessage(
        errorText(error) +
          ' 保存結果が不明です。' +
          (base
            ? '詳細を再取得して確認してください。'
            : '管理番号で検索して確認してください。'),
      );
      return;
    }
    if (
      error.code === 'ASSET_VERSION_LIMIT' ||
      [403, 404].includes(error.status)
    )
      setMode('blocked');
    const issues: Partial<Values> = {};
    for (const k of fields) {
      const messages = error.fields?.[k];
      if (messages?.length && !(base && k === 'asset_code'))
        issues[k] = messages.join(' ');
    }
    setErrors(issues);
    setMessage(errorText(error));
  }
  function submit(event: FormEvent) {
    event.preventDefault();
    if (sending.current || mode !== 'ready') return;
    const { data, errors: issues } = validate(values);
    setErrors(issues);
    setMessage('');
    if (Object.keys(issues).length) return;
    const patch = base && changes(data, base);
    if (patch && Object.keys(patch).length === 1) {
      setMessage('変更された項目がありません。');
      return;
    }
    const headers = { 'X-CSRF-Token': access.view.csrf };
    sending.current = true;
    setBusy(true);
    void request<Asset>(
      (signal) =>
        base && patch
          ? api.PATCH('/api/v1/assets/{id}', {
              signal,
              headers,
              params: { path: { id: base.id } },
              body: patch,
            })
          : api.POST('/api/v1/assets', { signal, headers, body: data }),
      (row) => {
        if (
          !validVersion(row.version) ||
          !row.id ||
          (base && base.id !== row.id)
        ) {
          failed({ status: 0 });
          return;
        }
        access.navigate(list + '/' + row.id);
      },
      failed,
    );
  }
  function compare() {
    if (!base || sending.current) return;
    sending.current = true;
    setBusy(true);
    void request<Asset>(
      (signal) =>
        api.GET('/api/v1/assets/{id}', {
          signal,
          cache: 'no-store',
          params: { path: { id: base.id } },
        }),
      (row) => {
        finish();
        if (!validVersion(row.version) || row.id !== base.id) {
          setMessage('最新の版を確認できません。再取得してください。');
          return;
        }
        setLatest(row);
        setMessage('変更点を確認し、最新の内容を基に再編集してください。');
      },
      (e) => {
        finish();
        setMessage(errorText(e) + ' 最新の内容を取得できませんでした。');
      },
    );
  }
  function resume() {
    if (!latest || !base) return;
    const merged = valuesOf(latest);
    const diff = changes(validate(values).data, base);
    for (const k of fields) if (Object.hasOwn(diff, k)) merged[k] = values[k];
    setBase(latest);
    setValues(merged);
    setLatest(undefined);
    setMode('ready');
    setMessage(
      '最新の版に入力した変更を反映しました。内容を確認して保存してください。',
    );
  }
  return (
    <form
      className="card editor"
      onSubmit={submit}
      noValidate
      autoComplete="off"
    >
      {message && (
        <div role="alert" ref={alert} tabIndex={-1}>
          {message}
        </div>
      )}
      {mode === 'unknown' && (
        <button
          type="button"
          onClick={() =>
            access.navigate(
              base ? back : listURL({ q: validate(values).data.asset_code }),
            )
          }
        >
          {base ? '詳細を再取得' : '管理番号で検索'}
        </button>
      )}
      {mode === 'conflict' &&
        (!latest ? (
          <button disabled={busy} type="button" onClick={compare}>
            最新の内容を取得
          </button>
        ) : (
          <>
            <div
              className="table"
              role="region"
              aria-label="変更内容の比較"
              tabIndex={0}
            >
              <table>
                <thead>
                  <tr>
                    <th>項目</th>
                    <th>入力内容</th>
                    <th>最新の内容（版 {latest.version}）</th>
                  </tr>
                </thead>
                <tbody>
                  {fields
                    .filter((k) => k !== 'asset_code')
                    .map((k) => (
                      <tr key={k}>
                        <th scope="row">{labels[k]}</th>
                        <td>{comparison(normalize(k, values[k]))}</td>
                        <td>{comparison(latest[k])}</td>
                      </tr>
                    ))}
                </tbody>
              </table>
            </div>
            <button type="button" onClick={resume}>
              最新の版を基に再編集
            </button>
          </>
        ))}
      <div className="formgrid">
        {fields.map((k) => {
          const required = ['asset_code', 'name', 'category'].includes(k);
          const props = {
            id: 'field-' + k,
            name: k,
            value: values[k],
            required,
            disabled: busy || mode !== 'ready',
            readOnly: k === 'asset_code' && !!base,
            'aria-invalid': !!errors[k],
            'aria-describedby': 'help-' + k + (errors[k] ? ' error-' + k : ''),
            onChange: (e: FormEvent<HTMLInputElement | HTMLTextAreaElement>) =>
              setValues({ ...values, [k]: e.currentTarget.value }),
          };
          return (
            <div key={k} className={k === 'notes' ? 'wide' : ''}>
              <label htmlFor={props.id}>{labels[k]}</label>
              <small id={'help-' + k}>
                {props.readOnly
                  ? '変更不可'
                  : (required ? '必須' : '任意') +
                    ' · ' +
                    limits[k] +
                    '文字以内'}
                {k === 'notes' && ' 機密情報は入力しないでください。'}
                {k === 'asset_code' && !base && ' 半角英数字・ハイフン・下線'}
              </small>
              {k === 'notes' ? (
                <textarea {...props} rows={5} />
              ) : (
                <input {...props} />
              )}
              {errors[k] && (
                <span className="error" role="alert" id={'error-' + k}>
                  {errors[k]}
                </span>
              )}
            </div>
          );
        })}
      </div>
      <p>
        状態
        <span className={'badge ' + (base?.status ?? 'AVAILABLE')}>
          {statuses[base?.status ?? 'AVAILABLE']}
        </span>
        {base && '版 ' + base.version}
      </p>
      <div className="actions">
        <button className="primary" disabled={busy || mode !== 'ready'}>
          {busy ? '処理中…' : '保存'}
        </button>
        <a href={back}>キャンセル</a>
      </div>
    </form>
  );
}
