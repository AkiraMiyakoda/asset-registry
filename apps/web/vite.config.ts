import react from '@vitejs/plugin-react';
import { createLogger, defineConfig } from 'vite';

// Vite's default proxy error includes the complete request URL.
const logger = createLogger();
const reportError = logger.error.bind(logger);
logger.error = (message, options) => {
  if (message.includes('proxy error:')) {
    reportError('API proxy error');
    return;
  }
  reportError(message, options);
};

const apiProxy = {
  target: process.env.API_PROXY_TARGET ?? 'http://127.0.0.1:8000',
};

export default defineConfig({
  customLogger: logger,
  plugins: [react()],
  server: {
    host: '127.0.0.1',
    port: 5173,
    strictPort: true,
    proxy: {
      '^/healthz(?:$|\\?)': apiProxy,
      '^/api/v1(?:/|$|\\?)': apiProxy,
    },
  },
});
