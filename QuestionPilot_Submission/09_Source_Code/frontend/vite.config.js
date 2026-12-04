import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// Local development: `npm run dev` proxies /api to the deployed CloudFront address (set API_PROXY).
export default defineConfig({
  plugins: [react()],
  server: { proxy: process.env.API_PROXY ? { '/api': { target: process.env.API_PROXY, changeOrigin: true } } : {} },
  test: { environment: 'jsdom' },
  build: { sourcemap: false },
});
