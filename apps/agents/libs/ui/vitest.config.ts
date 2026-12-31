import tailwindcss from '@tailwindcss/vite';
import react from '@vitejs/plugin-react';
import { playwright } from '@vitest/browser-playwright';
import { librariesAsTheyStand } from 'pilot-ui/libraries';
import { commands, noTimersModule } from 'pilot-ui/testing/settings';
import { defineConfig } from 'vitest/config';

// The zone the tests read their clocks in, Node's and the browser's.
const ZONE = 'Europe/Amsterdam';

// What a red test leaves, which git ignores.
const RESULTS = 'test-results';

// Milliseconds. The suite runs beside whatever else its node has, on one core in the build, so that nothing in
// it is a matter of how fast that goes: each is the time after which something is taken for hung.
const START = 300_000;
const TEST = 120_000;
const LOOK = 30_000;

/**
 * The library's unit tests, beside the code they test: `*.test.ts` in Node, for logic called with its
 * arguments, and in headless Chromium, for what is drawn of the data it is given, `*.browser.test.tsx`. Those of
 * how the project takes pilot-ui stand in tests/, and run in Node. They have no backend and nothing of an app. It
 * runs whole and on one worker, and so takes no test suite lock.
 */
export default defineConfig({
  plugins: [react(), tailwindcss(), librariesAsTheyStand(import.meta.dirname)],
  test: {
    // Chromium's tests open a port on the loopback alone: open to the network, Vitest turns off CDP and its writes.
    api: { host: '127.0.0.1' },
    maxWorkers: 1,
    attachmentsDir: `${RESULTS}/attachments`,
    projects: [
      {
        test: {
          name: 'unit',
          environment: 'node',
          env: { TZ: ZONE },
          include: ['{src,tests}/**/*.test.{ts,tsx}'],
          exclude: ['src/**/*.browser.test.{ts,tsx}'],
          testTimeout: TEST,
        },
      },
      {
        // Every package a page takes, bundled before the first test, beside those of pilot-ui's, which its plugin
        // names: one met later, on a cold cache as the build's, reloads the page under the tests that run, which
        // fails them.
        optimizeDeps: {
          include: [
            'react',
            'react/jsx-dev-runtime',
            'react-dom/client',
            'vitest-browser-react',
            'vitest-browser-react/pure',
            '@sinonjs/fake-timers',
            '@tanstack/react-query',
            'clsx',
            'lucide-react',
          ],
          esbuildOptions: { plugins: [noTimersModule] },
        },
        test: {
          name: 'chromium',
          include: [],
          setupFiles: ['./tests/setup.browser.ts'],
          testTimeout: TEST,
          // A test file's own page, the second half of the start, which Vitest takes from here alone.
          env: { VITEST_BROWSER_IFRAME_TIMEOUT: String(START) },
          expect: { poll: { timeout: LOOK } },
          browser: {
            enabled: true,
            headless: true,
            connectTimeout: START,
            // A test sizes its own with page.viewport(), and the next starts on this one again (pilot-ui's page.ts).
            viewport: { width: 1280, height: 720 },
            commands,
            screenshotDirectory: `${RESULTS}/screenshots`,
            // `--browser.trace=retain-on-failure` keeps Playwright's trace of each failed test here.
            trace: { mode: 'off', tracesDir: `${RESULTS}/traces` },
            instances: [
              {
                browser: 'chromium',
                name: 'browser',
                include: ['src/**/*.browser.test.{ts,tsx}'],
                provider: playwright({ actionTimeout: LOOK, contextOptions: { timezoneId: ZONE } }),
              },
            ],
          },
        },
      },
    ],
  },
});
