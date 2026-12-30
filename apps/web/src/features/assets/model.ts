import type { components, operations } from '../../api/generated/schema';

export type Asset = components['schemas']['AssetResponse'];
export type Page = components['schemas']['AssetPage'];
export type Query = NonNullable<
  operations['listAssets']['parameters']['query']
>;
export type Draft = Required<components['schemas']['AssetCreate']>;
export type Field = keyof Draft;
export const labels = {
  asset_code: '管理番号',
  name: '資産名',
  category: 'カテゴリ',
  manufacturer: 'メーカー',
  model: '型番',
  serial_number: 'シリアル番号',
  notes: '備考',
};
export const fields = Object.keys(labels) as Field[];
export const limits = {
  asset_code: 40,
  name: 120,
  category: 80,
  manufacturer: 120,
  model: 120,
  serial_number: 120,
  notes: 2000,
};
export const statuses = {
  AVAILABLE: '利用可能',
  ON_LOAN: '貸出中',
  MAINTENANCE: 'メンテナンス中',
  RETIRED: '廃棄・除籍済み',
};
export function validVersion(v: unknown): v is number {
  return typeof v === 'number' && Number.isSafeInteger(v) && v > 0;
}
export function date(iso: string) {
  return new Intl.DateTimeFormat('ja-JP', {
    timeZone: 'Asia/Tokyo',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hourCycle: 'h23',
  }).format(new Date(iso));
}

// Python str.strip() also strips U+001C–1F and U+0085 but keeps U+FEFF.
function space(c: string) {
  const n = c.charCodeAt(0);
  return (n >= 28 && n <= 31) || /\p{White_Space}/u.test(c);
}
export function strip(value: string) {
  let start = 0,
    end = value.length;
  while (start < end && space(value.charAt(start))) start++;
  while (end > start && space(value.charAt(end - 1))) end--;
  return value.slice(start, end);
}
export function invalid(value: string, max: number) {
  return (
    value.includes('\0') ||
    /[\ud800-\udfff]/u.test(value) ||
    [...value].length > max
  );
}
export function normalize(key: Field, raw: string) {
  const value = strip(raw);
  if (key === 'notes') return value ? raw.replace(/\r\n?/g, '\n') : null;
  if (key === 'asset_code')
    return /^[a-zA-Z0-9_-]+$/.test(value) ? value.toUpperCase() : value;
  return value || null;
}
export function validate(values: Record<Field, string>) {
  const errors: Partial<Record<Field, string>> = {};
  const data = {} as Draft;
  for (const key of fields) {
    const value = normalize(key, values[key]);
    if (key === 'asset_code' && value && !/^[A-Z0-9_-]+$/.test(value))
      errors[key] = '半角英数字、ハイフン、下線のみ使用できます。';
    else if (!value && ['name', 'category', 'asset_code'].includes(key))
      errors[key] = labels[key] + 'を入力してください。';
    else if (value && invalid(value, limits[key]))
      errors[key] =
        `使用できる文字で` + limits[key] + '文字以内にしてください。';
    Object.assign(data, { [key]: value });
  }
  return { errors, data };
}
export function changes(
  data: Draft,
  base: Asset,
): components['schemas']['AssetPatch'] {
  return {
    version: base.version,
    ...Object.fromEntries(
      fields
        .filter((k) => k !== 'asset_code' && data[k] !== base[k])
        .map((k) => [k, data[k]]),
    ),
  };
}

export const dashboard = '#/dashboard';
export const list = '#/assets';
export function listURL(query: Query) {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(query))
    if (v != null && v !== '') p.set(k, String(v));
  return p.size ? list + '?' + p : list;
}
export function parseQuery(hash: string): Query | undefined {
  const p = new URLSearchParams(hash.slice(list.length + 1));
  const q = strip(p.get('q') ?? ''),
    category = strip(p.get('category') ?? ''),
    status = p.get('status');
  const page = p.get('page') ?? '1',
    size = p.get('page_size') ?? '20';
  if (
    [...p.keys()].some(
      (k) =>
        !['q', 'category', 'status', 'page', 'page_size'].includes(k) ||
        p.getAll(k).length !== 1,
    ) ||
    invalid(q, 120) ||
    invalid(category, 80) ||
    (status !== null && !Object.hasOwn(statuses, status)) ||
    !/^\d+$/.test(page) ||
    +page < 1 ||
    +page > 2147483647 ||
    !/^\d+$/.test(size) ||
    +size < 1 ||
    +size > 100
  )
    return;
  return {
    q: q || undefined,
    category: category || undefined,
    status: (status ?? undefined) as Query['status'],
    page: +page,
    page_size: +size,
  };
}
export const loans = '#/loans';
function loanQuery(hash: string) {
  const p = new URLSearchParams(hash.slice(loans.length + 1));
  if ([...p.keys()].some((k) => k !== 'page' && k !== 'page_size')) return;
  const query = parseQuery(list + '?' + p);
  if (query) return { page: query.page!, page_size: query.page_size! };
}
export function confirmedRoute(epoch: string) {
  const hash = location.hash;
  const saved = history.state?.session_epoch;
  const mismatch = saved !== undefined && saved !== epoch;
  const historyPage = hash.startsWith(loans + '?');
  const reset =
    mismatch ||
    (hash.includes('?') &&
      (saved !== epoch ||
        (historyPage
          ? !loanQuery(hash)
          : !hash.startsWith(list + '?') || !parseQuery(hash))));
  const route = !hash ? dashboard : reset ? (historyPage ? loans : list) : hash;
  history.replaceState({ session_epoch: epoch }, '', route);
  return route;
}
export function discardSearch() {
  if (location.hash.includes('?'))
    history.replaceState(
      null,
      '',
      location.hash.startsWith(loans + '?') ? loans : list,
    );
}
export function routeInfo(hash: string) {
  if (hash === loans || hash.startsWith(loans + '?'))
    return {
      kind: 'loans',
      query: loanQuery(hash) ?? { page: 1, page_size: 20 },
    } as const;
  const match =
    /^#\/assets\/([a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12})(\/edit)?$/i.exec(
      hash,
    );
  if (hash === list || hash.startsWith(list + '?'))
    return { kind: 'list', query: parseQuery(hash) } as const;
  if (hash === list + '/new') return { kind: 'new' } as const;
  if (match?.[1])
    return { kind: match[2] ? 'edit' : 'detail', id: match[1] } as const;
  return { kind: 'unknown' } as const;
}
