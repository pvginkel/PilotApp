import { defineConfig, devices } from '@playwright/test';
import * as path from 'path';
import * as fs from 'fs';
import { config } from 'dotenv';

const testEnvPath = path.resolve(process.cwd(), '.env.test');
if (fs.existsSync(testEnvPath)) {
  config({ path: testEnvPath, quiet: true });
}

export default defineConfig({
  testDir: './tests',
  // A `*.test.ts` there is the unit suite's (vitest.config.ts), which Playwright cannot load.
  testMatch: '**/*.spec.ts',
  fullyParallel: true,
  forbidOnly: !!process.env.CI,
  retries: 0,
  // One worker, for the whole suite too: it is over in seconds.
  workers: 1,
  // Exclude @slow tests by default unless INCLUDE_SLOW_TESTS=true
  grep: process.env.INCLUDE_SLOW_TESTS ? undefined : /^(?!.*@slow)/,
  reporter: [
    ['list'],
    ['html', {
      outputFolder: 'playwright-report',
      open: process.env.CI || process.env.CLAUDECODE || process.env.CODEX_MANAGED_BY_NPM ? 'never' : 'on-failure'
    }]
  ],

  use: {
    headless: true,
    viewport: { width: 1280, height: 720 },
    ignoreHTTPSErrors: true,
    // No video by default: recording every test costs CPU and disk across the
    // workers. PLAYWRIGHT_RETAIN_VIDEO=true keeps the videos of failed tests.
    video: process.env.PLAYWRIGHT_RETAIN_VIDEO === 'true' ? 'retain-on-failure' : 'off',
    screenshot: 'only-on-failure',
    trace: 'on-first-retry',
  },

  // A whole test's budget, each of its waits on its own below: a node loaded by other
  // environments slows a test past Playwright's default of 30 s.
  timeout: 60_000,

  expect: {
    timeout: 10000,
  },

  projects: [
    {
      name: 'chromium',
      use: { ...devices['Desktop Chrome'] },
    },
  ],

  outputDir: 'test-results/',
  // A passing test's folder is removed: the log a failed test keeps there is its worker's whole
  // log so far.
  preserveOutput: 'failures-only',

  globalSetup: './tests/support/global-setup.ts',
  globalTeardown: './tests/support/global-teardown.ts',
});
