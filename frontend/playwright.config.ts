import { defineConfig, devices } from '@playwright/test';
import * as path from 'path';
import * as fs from 'fs';
import { config } from 'dotenv';
import { detectFlakes } from './tests/support/detect-flakes';
import { listedTests } from './tests/support/listed-tests';
import { selectedTests } from './tests/support/selected-tests';

const testEnvPath = path.resolve(process.cwd(), '.env.test');
if (fs.existsSync(testEnvPath)) {
  config({ path: testEnvPath, quiet: true });
}

// The detect-flakes mode in every run a session makes (tests/support/detect-flakes.ts): a failing
// test is rerun twice, one that passed only on a rerun keeps the run red, and past the cap a failing
// test is not rerun. CI's run keeps the template's settings, run-suite passing --retries=2.
const flakes = detectFlakes();

// The tests that went red, listed where DEV_FAILED_TESTS names a file, and run again alone where
// DEV_RERUN_TESTS names such a list: five times each and outside the detect-flakes mode, none
// retried (tests/support/listed-tests.ts). With neither set, the settings are Playwright's own.
const listed = listedTests();

// A selection of the suite, where a gate names what changed in DEV_CHANGED_FILES: a phase's, and
// every one after the full test run (tests/support/selected-tests.ts).
const selected = selectedTests();

export default defineConfig({
  testDir: './tests',
  // A `*.test.ts` there is the unit suite's (vitest.config.ts), which Playwright cannot load.
  testMatch: '**/*.spec.ts',
  fullyParallel: true,
  forbidOnly: !!process.env.CI,
  retries: flakes.retries,
  failOnFlakyTests: flakes.failOnFlakyTests,
  // A plain run, a targeted one, is on one worker and takes no test suite lock
  // (tests/support/test-suite-lock.ts). A whole run and a gate's selection give their own count:
  // the test verb's --workers=4, and CI's PLAYWRIGHT_WORKERS, which run-suite passes on.
  workers: 1,
  repeatEach: listed.repeatEach,
  // Exclude @slow tests by default unless INCLUDE_SLOW_TESTS=true
  grep: listed.grep ?? selected.grep ?? (process.env.INCLUDE_SLOW_TESTS ? undefined : /^(?!.*@slow)/),
  reporter: [
    ...flakes.reporters,
    ...listed.reporters,
    ...selected.reporters,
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

  // A whole test's budget, each of its waits on its own below. The longest specs make some fifty
  // backend round trips in turn, which a node loaded by other environments slows about threefold,
  // past Playwright's default of 30 s.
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
  // A passing test's folder is removed: each test's backend.log carries its worker's whole log so
  // far, so keeping every folder grows test-results/ with the square of the test count, and a
  // copy of it under a size cap left out the failing test's own log. The HTML report keeps each
  // test's logs as attachments.
  preserveOutput: 'failures-only',

  globalSetup: './tests/support/global-setup.ts',
  globalTeardown: './tests/support/global-teardown.ts',
});
