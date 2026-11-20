import { fileURLToPath } from 'node:url';
import base from '../../../src/frontend/vite.config.js';

export default {
 ...base,
 cacheDir: fileURLToPath(new URL('../../../work/r/vitest-app', import.meta.url)),
};
