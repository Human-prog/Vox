export default {
  testIgnore: ['**/.pytest_cache/**', '**/node_modules/**'],
  use: {
    baseURL: 'http://localhost:3000',
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
    video: 'retain-on-failure',
  },
  webServer: {
    command: 'npm start',
    port: 3000,
    timeout: 15000,
  },
};