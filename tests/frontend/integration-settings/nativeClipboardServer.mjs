import { fileURLToPath } from 'node:url';
import { createServer } from '../../../src/frontend/node_modules/vite/dist/node/index.js';

const backendOrigin = process.argv[2];
if (!/^http:\/\/127\.0\.0\.1:\d+$/.test(backendOrigin)) throw new Error('Native clipboard fixture backend origin invalid');
const root = fileURLToPath(new URL('../../../src/frontend/', import.meta.url));
const server = await createServer({
  configFile: root + 'vite.config.js', root,
  define: { __BACKEND_PROXY_ORIGIN__: JSON.stringify(backendOrigin) },
  server: { host: '0.0.0.0', port: 8128, strictPort: true, hmr: false, proxy: { '/api': { target: backendOrigin, changeOrigin: false } } },
  optimizeDeps: { entries: [fileURLToPath(new URL('./clipboardFixture.html', import.meta.url))] },
});
await server.listen();
console.log('K1_CLIPBOARD_SERVER_READY');
process.stdin.resume();
process.stdin.once('end', async () => { await server.close(); process.stdin.pause(); });
