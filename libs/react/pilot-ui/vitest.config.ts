import tailwindcss from '@tailwindcss/vite';
import react from '@vitejs/plugin-react';
import { playwright } from '@vitest/browser-playwright';
import { defineConfig } from 'vitest/config';
import type { BrowserInstanceOption } from 'vitest/node';
import { commands, noTimersModule } from './src/testing/settings.js';

// The zone the tests read their clocks in, Node's and the browser's.
const ZONE = 'Europe/Amsterdam';

// What a red test leaves, which git ignores.
const RESULTS = 'test-results';

// Milliseconds. The suite runs beside whatever else its node has, on one core in the build, so that nothing in
// it is a matter of how fast that goes: each is the time after which something is taken for hung.
const START = 300_000;
const TEST = 120_000;
const LOOK = 30_000;

/** Chromium with the pages of the tests that have this name before their `.test`. */
const chromium = (name: 'browser' | 'touch', screen: { hasTouch?: boolean } = {}): BrowserInstanceOption => ({
  browser: 'chromium',
  name,
  include: [`src/**/*.${name}.test.{ts,tsx}`],
  provider: playwright({ actionTimeout: LOOK, contextOptions: { timezoneId: ZONE, ...screen } }),
});

/**
 * The library's unit tests, beside the code they test: `*.test.ts` in Node, for logic called with its
 * arguments, and in headless Chromium, for what a page makes of a piece, `*.browser.test.tsx` on a page with
 * a mouse and `*.touch.test.tsx` on one with a touch screen. They have no backend and nothing of an app. It
 * runs whole and on one worker, and so takes no test suite lock.
 */
export default defineConfig({
  plugins: [react(), tailwindcss()],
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
          include: ['src/**/*.test.{ts,tsx}'],
          exclude: ['src/**/*.{browser,touch}.test.{ts,tsx}'],
          testTimeout: TEST,
        },
      },
      {
        // Every package a page takes, bundled before the first test: one met later, on a cold cache as the
        // build's, reloads the page under the tests that run, which fails them.
        optimizeDeps: {
          include: [
            'react',
            'react/jsx-dev-runtime',
            'react-dom/client',
            'vitest-browser-react',
            'vitest-browser-react/pure',
            '@sinonjs/fake-timers',
            '@radix-ui/react-dialog',
            '@radix-ui/react-toast',
            'clsx',
            'lucide-react',
            'tailwind-merge',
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
            // A test sizes its own with page.viewport(), and the next starts on this one again (page.ts).
            viewport: { width: 1280, height: 720 },
            commands,
            screenshotDirectory: `${RESULTS}/screenshots`,
            // `--browser.trace=retain-on-failure` keeps Playwright's trace of each failed test here.
            trace: { mode: 'off', tracesDir: `${RESULTS}/traces` },
            // A page's touch is its context's to have: turned on over CDP, it leaves the page no mouse.
            instances: [chromium('browser'), chromium('touch', { hasTouch: true })],
          },
        },
      },
    ],
  },
});
