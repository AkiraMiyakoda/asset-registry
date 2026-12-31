import { useEffect, useRef, useCallback } from 'react';
import type { components } from '../../api/generated/schema';
import {
  lockName,
  snapshot,
  sameSession,
  timeoutMs,
  type Access,
} from '../auth/session';
import { discardSearch } from './model';

type Result<T> = {
  data?: T;
  error?: components['schemas']['ErrorBody'];
  response: Response;
};
export type Failure = {
  status: number;
  code?: string;
  requestId?: string;
  fields?: Record<string, string[]>;
};
export function errorText({ status, code }: Failure) {
  if (code === 'ASSET_VERSION_LIMIT')
    return '更新可能な版の上限です。管理者に連絡してください。';
  switch (status) {
    case 403:
      return 'この操作は許可されていません。';
    case 404:
      return '対象の資産が見つかりません。';
    case 422:
      return '入力内容を確認してください。';
    case 503:
      return 'サービスを一時的に利用できません。';
    default:
      return '通信に失敗しました。';
  }
}

// Serialize confirmation and dispatch with authentication changes, not the network wait.
export function useRequest(access: Access, management = false) {
  const active = useRef<AbortController | undefined>(undefined);
  const { hash, view, signal: lifetime, refresh, signedOut } = access;
  useEffect(
    () => () => {
      active.current?.abort();
      active.current = undefined;
    },
    [lifetime],
  );
  return useCallback(
    async function execute<T>(
      send: (signal: AbortSignal) => Promise<Result<T>>,
      success: (data: T, response: Response) => void,
      failure: (error: Failure) => void,
    ) {
      if (lifetime.aborted || location.hash !== hash) return;
      active.current?.abort();
      const controller = new AbortController();
      active.current = controller;
      const abort = () => controller.abort();
      lifetime.addEventListener('abort', abort);
      const live = () =>
        active.current === controller &&
        !lifetime.aborted &&
        location.hash === hash;
      const timer = setTimeout(abort, timeoutMs);
      let started = false;
      try {
        const { signal } = controller;
        const pending = await navigator.locks.request(
          lockName,
          { signal },
          async () => {
            if (!live() || signal.aborted) return;
            const now = await snapshot(signal);
            if (!live() || signal.aborted) return;
            if (!now) return signedOut();
            if (
              !sameSession(view, now) ||
              history.state?.session_epoch !== view.identity.session_epoch
            ) {
              discardSearch();
              refresh();
              return;
            }
            started = true;
            return { result: send(signal) };
          },
        );
        if (!pending) {
          if (live() && signal.aborted) refresh(false, view);
          return;
        }
        const { response, data, error } = await pending.result;
        if (!live()) return;
        if (controller.signal.aborted) {
          failure({ status: 0 });
          return;
        }
        if (
          response.status === 401 ||
          (response.status === 403 &&
            (management || error?.code === 'PASSWORD_CHANGE_REQUIRED'))
        ) {
          discardSearch();
          if (management && response.status === 401) signedOut();
          else refresh(false, view);
          return;
        }
        if (response.ok && data) success(data, response);
        else
          failure({
            status: response.status,
            code: error?.code,
            requestId:
              response.headers.get('x-request-id') ?? error?.request_id,
            fields: error?.field_errors,
          });
      } catch {
        if (!live()) return;
        if (started) failure({ status: 0 });
        else {
          discardSearch();
          refresh(false, view);
        }
      } finally {
        clearTimeout(timer);
        lifetime.removeEventListener('abort', abort);
        if (active.current === controller) active.current = undefined;
      }
    },
    [hash, lifetime, view, refresh, signedOut, management],
  );
}
