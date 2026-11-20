import base from '../../../src/frontend/vite.config.js';

export default {
  ...base,
  test: {
    ...base.test,
    environmentOptions: { jsdom: { url: 'http://127.0.0.1:8139/' } },
    include: ['../../tests/frontend/integration-library/weeklyReview.real.jsx'],
    testTimeout: 180000,
  },
};
