import { StrictMode, useEffect, useState } from 'react';
import { createRoot } from 'react-dom/client';

type ConnectionStatus = 'loading' | 'connected' | 'failed';

const messages: Record<ConnectionStatus, string> = {
  loading: 'API に接続しています…',
  connected: 'API に接続できました',
  failed: 'API への通信に失敗しました',
};

async function checkHealth(signal: AbortSignal): Promise<void> {
  const response = await fetch('/healthz', { cache: 'no-store', signal });
  if (!response.ok) {
    throw new Error('Unexpected health response status');
  }

  const body: unknown = await response.json();
  if (typeof body !== 'object' || body === null || !('status' in body) || body.status !== 'ok') {
    throw new Error('Unexpected health response body');
  }
}

function App() {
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
      <h1>Asset Registry</h1>
      <p role="status">{messages[status]}</p>
    </main>
  );
}

const root = document.getElementById('root');
if (!root) throw new Error('Missing application root');
createRoot(root).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
