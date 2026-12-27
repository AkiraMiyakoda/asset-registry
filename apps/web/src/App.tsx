import './style.css';
import { useEffect, useState } from 'react';
import { api } from './api/client';
import { AuthPanel } from './features/auth/AuthPanel';

type ConnectionStatus = 'loading' | 'connected' | 'failed';

const messages: Record<ConnectionStatus, string> = {
  loading: 'API に接続しています…',
  connected: 'API に接続できました',
  failed: 'API への通信に失敗しました',
};

async function checkHealth(signal: AbortSignal): Promise<void> {
  const { response, data: body } = await api.GET('/healthz', {
    cache: 'no-store',
    signal,
  });
  if (!response.ok) {
    throw new Error('Unexpected health response status');
  }

  if (body?.status !== 'ok') {
    throw new Error('Unexpected health response body');
  }
}

export function App() {
  const [status, setStatus] = useState<ConnectionStatus>('loading');

  useEffect(() => {
    const controller = new AbortController();
    let active = true;
    const timeout = window.setTimeout(() => controller.abort(), 5000);

    void checkHealth(controller.signal)
      .then(
        () => {
          if (active) setStatus('connected');
        },
        () => {
          if (active) setStatus('failed');
        },
      )
      .finally(() => window.clearTimeout(timeout));

    return () => {
      active = false;
      window.clearTimeout(timeout);
      controller.abort();
    };
  }, []);

  return (
    <main>
      <header>
        <h1>Asset Registry</h1>
        <p className={status} role="status">
          {messages[status]}
        </p>
      </header>
      {status === 'connected' && <AuthPanel />}
    </main>
  );
}
