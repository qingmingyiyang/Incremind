import base from '../../../src/frontend/vite.config.js';

export default { ...base, test: { ...base.test,
  environmentOptions: { jsdom: { url: 'http://127.0.0.1:8159' } },
  include: ['../../tests/frontend/integration-weekly-numbers/weeklyNumbers.real.jsx'],
  testTimeout: 180000,
} };
