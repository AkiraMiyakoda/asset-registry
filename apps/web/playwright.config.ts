import { defineConfig, devices } from '@playwright/test';

export default defineConfig({
  testDir: './e2e',
  fullyParallel: false,
  workers: 1,
  outputDir: process.env.TEST_PRIVATE_OUTPUT
    ? `${process.env.TEST_PRIVATE_OUTPUT}/playwright`
    : 'test-results/playwright',
  reporter: [
    ['./e2e/private-diagnostics.ts'],
    [
      'junit',
      {
        outputFile: process.env.TEST_PRIVATE_OUTPUT
          ? `${process.env.TEST_PRIVATE_OUTPUT}/report.xml`
          : 'test-results/e2e.xml',
      },
    ],
  ],
  use: {
    ...devices['Desktop Chrome'],
    browserName: 'chromium',
    baseURL: process.env.TEST_WEB_URL,
    trace: 'off',
    video: 'off',
    screenshot: 'off',
  },
});
