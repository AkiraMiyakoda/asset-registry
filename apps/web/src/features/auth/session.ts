import type { components } from '../../api/generated/schema';
import { api } from '../../api/client';
import { validTimestamp } from '../../api/timestamp';
type Identity = components['schemas']['Identity'];

export type Snapshot = { identity: Identity; csrf: string };
export const lockName = 'asset-registry-auth';
export const timeoutMs = 8000;

export class UnconfirmedIdentity extends Error {}

export async function snapshot(
  signal: AbortSignal,
): Promise<Snapshot | undefined> {
  const user = await api.GET('/api/v1/auth/me', { signal, cache: 'no-store' });
  if (user.response.status === 401) return;
  if (user.response.status !== 200)
    throw new Error('Authentication unavailable');
  if (!validIdentity(user.data)) throw new UnconfirmedIdentity();
  signal.throwIfAborted();
  const csrf = await api.GET('/api/v1/auth/csrf', {
    signal,
    cache: 'no-store',
  });
  if (csrf.response.status === 401) return;
  if (csrf.response.status !== 200 || !text(csrf.data?.csrf_token))
    throw new Error('Authentication unavailable');
  signal.throwIfAborted();
  const confirmed = await api.GET('/api/v1/auth/me', {
    signal,
    cache: 'no-store',
  });
  if (confirmed.response.status === 401) return;
  if (
    confirmed.response.status !== 200 ||
    !sameIdentity(user.data, confirmed.data)
  ) {
    throw new UnconfirmedIdentity();
  }
  return { identity: confirmed.data, csrf: csrf.data.csrf_token };
}

function text(value: unknown): value is string {
  return typeof value === 'string' && value.trim().length > 0;
}

// Generated types do not validate incoming JSON. Omission must never grant business access.
export function validIdentity(value: Identity | undefined): value is Identity {
  const user = value?.user;
  return (
    value !== undefined &&
    typeof value?.must_change_password === 'boolean' &&
    typeof value.session_epoch === 'string' &&
    /^[a-f0-9]{64}$/.test(value.session_epoch) &&
    typeof value.expires_at === 'string' &&
    validTimestamp(value.expires_at) &&
    Number.isFinite(Date.parse(value.expires_at)) &&
    user?.is_active === true &&
    (user.role === 'ADMIN' || user.role === 'MEMBER') &&
    typeof user.id === 'string' &&
    /^[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}$/i.test(user.id) &&
    text(user.email) &&
    text(user.display_name)
  );
}

export function sameIdentity(
  a: Identity,
  b: Identity | undefined,
): b is Identity {
  return (
    validIdentity(a) &&
    validIdentity(b) &&
    a.session_epoch === b.session_epoch &&
    a.must_change_password === b.must_change_password &&
    a.user.id === b.user.id &&
    a.user.role === b.user.role &&
    a.user.email === b.user.email &&
    a.user.display_name === b.user.display_name &&
    a.expires_at === b.expires_at
  );
}

export function sameSession(a: Snapshot, b: Snapshot | undefined) {
  return !!b && sameIdentity(a.identity, b.identity) && a.csrf === b.csrf;
}
export type Access = {
  view: Snapshot;
  hash: string;
  generation: number;
  signal: AbortSignal;
  signedOut: () => void;
  refresh: (preserve?: boolean, rejected?: Snapshot) => void;
  navigate: (hash: string) => void;
};
