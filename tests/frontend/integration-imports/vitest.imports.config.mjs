import base from '../../../src/frontend/vite.config.js';

export default { ...base, test: { ...base.test,
  environmentOptions: { jsdom: { url: 'http://127.0.0.1:8155' } },
  include: ['../../tests/frontend/integration-imports/skillImportCapabilities.real.jsx'],
  testTimeout: 180000,
} };
