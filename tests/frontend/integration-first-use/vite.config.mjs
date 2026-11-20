import { fileURLToPath } from 'node:url';
import { mergeConfig } from '../../../src/frontend/node_modules/vite/dist/node/index.js';
import base from '../../../src/frontend/vite.config.js';

export default mergeConfig(base, {
  cacheDir: fileURLToPath(new URL('../../../work/first-use/vite-cache', import.meta.url)),
  define: { __BACKEND_PROXY_ORIGIN__: JSON.stringify('http://127.0.0.1:8164') },
  server: { host: '127.0.0.1', port: 8165, strictPort: true,
    proxy: { '/api': { target: 'http://127.0.0.1:8164', changeOrigin: false, ws: true } } },
});
