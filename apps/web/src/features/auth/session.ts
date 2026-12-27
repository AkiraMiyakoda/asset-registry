import type { components } from '../../api/generated/schema';
import { api } from '../../api/client';
type Identity = components['schemas']['Identity'];

export type Snapshot = { identity: Identity; csrf: string };
export const lockName = 'asset-registry-auth';
export const timeoutMs = 8000;

export async function snapshot(
  signal: AbortSignal,
): Promise<Snapshot | undefined> {
  const user = await api.GET('/api/v1/auth/me', { signal, cache: 'no-store' });
  if (user.response.status === 401) return;
  if (!user.data || !validEpoch(user.data.session_epoch))
    throw new Error('Authentication unavailable');
  const csrf = await api.GET('/api/v1/auth/csrf', {
    signal,
    cache: 'no-store',
  });
  if (csrf.response.status === 401) return;
  if (!csrf.data?.csrf_token) throw new Error('Authentication unavailable');
  const confirmed = await api.GET('/api/v1/auth/me', {
    signal,
    cache: 'no-store',
  });
  if (confirmed.response.status === 401) return;
  if (
    !confirmed.data ||
    confirmed.data.session_epoch !== user.data.session_epoch ||
    confirmed.data.user.role !== user.data.user.role ||
    confirmed.data.user.id !== user.data.user.id ||
    confirmed.data.expires_at !== user.data.expires_at
  ) {
    throw new Error('Authentication changed');
  }
  return { identity: confirmed.data, csrf: csrf.data.csrf_token };
}

function validEpoch(value: unknown) {
  return typeof value === 'string' && /^[0-9a-f]{64}$/.test(value);
}
export function sameSession(a: Snapshot, b: Snapshot | undefined) {
  return (
    b !== undefined &&
    a.identity.session_epoch === b.identity.session_epoch &&
    a.identity.user.id === b.identity.user.id &&
    a.identity.user.role === b.identity.user.role &&
    a.identity.expires_at === b.identity.expires_at &&
    a.csrf === b.csrf
  );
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
