import type { components, operations } from '../../api/generated/schema';
import type { api } from '../../api/client';
import { validTimestamp } from '../../api/timestamp';
import { invalid, strip } from '../assets/model';
import type { Failure } from '../assets/useRequest';

export type Detail = components['schemas']['UserDetail'];
export type Row = components['schemas']['UserRow'];
export type Page = components['schemas']['UserPage'];
export type Query = NonNullable<operations['listUsers']['parameters']['query']>;
export type Writer = Pick<typeof api, 'POST' | 'PATCH'>;
export const directory = '#/users';
export const initial: Query = { page: 1, page_size: 20 };
export const management = (hash: string) =>
  hash === directory ||
  hash.startsWith(directory + '/') ||
  hash.startsWith(directory + '?');
export const uuid = (s: unknown): s is string =>
  typeof s === 'string' &&
  /^[a-f\d]{8}-[a-f\d]{4}-4[a-f\d]{3}-[89ab][a-f\d]{3}-[a-f\d]{12}$/i.test(s);
export const roleName = (role: Row['role']) =>
  role === 'ADMIN' ? '管理者' : '一般利用者';
export const activeName = (active: boolean) => (active ? '有効' : '無効');
export function validText(v: string, max: number) {
  return !!strip(v) && !invalid(v, max) && !/[\p{Cc}]/u.test(v);
}
// Match the API's ASCII comparison form. The server remains the final
// email validator. URL is only used for local IDN conversion, never for I/O.
export function canonicalEmail(raw: string) {
  const email = strip(raw).toLowerCase();
  if (!validText(email, 254)) return;
  const [local, domain, extra] = email.split('@');
  if (
    !local ||
    !domain ||
    extra !== undefined ||
    !/^[\x21-\x7e]+$/u.test(local) ||
    /[^a-z0-9.\u0080-\u{10ffff}-]|\s/u.test(domain)
  )
    return;
  try {
    const host = new URL('https://' + domain).hostname;
    const labels = host.split('.');
    const result = local + '@' + host;
    if (
      labels.length < 2 ||
      !/[a-z]/.test(labels.at(-1) ?? '') ||
      labels.some(
        (label) =>
          !/^[a-z0-9-]+$/.test(label) ||
          label.startsWith('-') ||
          label.endsWith('-') ||
          label.length > 63,
      ) ||
      result.length > 254
    )
      return;
    return result;
  } catch {
    return;
  }
}
function row(r: Row) {
  return (
    r &&
    uuid(r.id) &&
    typeof r.email === 'string' &&
    validText(r.email, 254) &&
    typeof r.display_name === 'string' &&
    validText(r.display_name, 80) &&
    (r.role === 'ADMIN' || r.role === 'MEMBER') &&
    typeof r.is_active === 'boolean'
  );
}
export function validDetail(u: Detail, id?: string) {
  return (
    row(u) &&
    (!id || u.id === id) &&
    uuid(u.edit_token) &&
    validTimestamp(u.created_at) &&
    validTimestamp(u.updated_at) &&
    typeof u.must_change_password === 'boolean' &&
    typeof u.terminal_on_disable === 'boolean' &&
    typeof u.disable_blocks_reactivation === 'boolean' &&
    ['available', 'last', 'blocked'].includes(u.temporary_issue)
  );
}
export function validPage(p: Page, q: Query) {
  return (
    p.page === q.page &&
    p.page_size === q.page_size &&
    Number.isSafeInteger(p.total) &&
    p.total >= 0 &&
    Array.isArray(p.items) &&
    p.items.length ===
      Math.max(
        0,
        Math.min(p.page_size, p.total - (p.page - 1) * p.page_size),
      ) &&
    new Set(p.items.map((r) => r?.id)).size === p.items.length &&
    p.items.every(
      (r) =>
        row(r) &&
        (!q.role || q.role === r.role) &&
        (!q.is_active || String(r.is_active) === q.is_active),
    )
  );
}
export function explain({ status, code }: Failure) {
  if (status === 409) {
    switch (code) {
      case 'ACTIVE_LOANS':
        return '貸出中の資産をすべて返却してから無効化してください。';
      case 'EMAIL_EXISTS':
        return 'このメールアドレスは既に登録されています。';
      case 'LAST_ADMIN':
        return '通常利用できる最後の管理者を残してください。';
      case 'AUTH_VERSION_LIMIT':
        return '認証版の上限です。通常の操作で復旧できない場合は管理者に保守対応を依頼してください。';
      default:
        return '情報が変更されました。最新の内容を確認して操作を選び直してください。';
    }
  }
  if (status === 404) return 'ユーザーが見つかりません。';
  if (status === 429) return '操作回数の上限です。時間をおいてください。';
  if (status === 422) return '入力内容を確認してください。';
  if (status === 503) return 'サービスを一時的に利用できません。';
  return 'データを取得できませんでした。';
}
