import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';

const apiProxy = {
  target: process.env.API_PROXY_TARGET ?? 'http://127.0.0.1:8000',
};

export default defineConfig({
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
