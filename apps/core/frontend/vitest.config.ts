import type { Plugin, PluginOption } from 'vite';
import { defineConfig } from 'vitest/config';
import { playwright } from '@vitest/browser-playwright';
import type { BrowserInstanceOption } from 'vitest/node';
import { librariesOf } from 'pilot-ui/libraries';
import { commands, noTimersModule } from 'pilot-ui/testing/settings';
import { dependencies } from './package.json';
import appConfig from './vite.config';

// The zone the tests read their clocks in, Node's and the browser's.
const ZONE = 'Europe/Amsterdam';

// Beside Playwright's own: git and the image's build leave the folder out.
const RESULTS = 'test-results/unit';

// Milliseconds. The suite runs beside whatever else its node has, on one core in the build, so that nothing in
// it is a matter of how fast that goes: each is the time after which something is taken for hung.
const START = 300_000;
const TEST = 120_000;
const LOOK = 30_000;

/** The app's plugins but the one that asks after a backend, which no test here has. */
const withoutBackend = (plugin: PluginOption): boolean =>
  !(plugin && typeof plugin === 'object' && 'name' in plugin && plugin.name === 'backend-proxy-status');

/** Answers the API's addresses with an error, where Vite's own answer is the page's HTML, with a 200. */
const noBackend: Plugin = {
  name: 'no-backend',
  configureServer(server) {
    server.middlewares.use('/api', (_req, res) => {
      res.statusCode = 501;
      res.end('A unit test has no backend');
    });
  },
};

// Each file named as a test is one project's, and none is left unrun or run twice: one for a page says
// which by the word before its `.test`, and every other is Node's, where one that draws a component
// does not load. Under tests/, a `*.spec.ts` is Playwright's.
const TESTS = ['src/**/*.{test,spec}.{ts,tsx}', 'tests/**/*.test.{ts,tsx}'];
const PAGE_TESTS = 'src/**/*.{browser,touch}.{test,spec}.{ts,tsx}';

/** Chromium with the pages of a project's own, which takes the tests that have its name before their `.test`. */
const chromium = (name: 'browser' | 'touch', screen: { hasTouch?: boolean } = {}): BrowserInstanceOption => ({
  browser: 'chromium',
  name,
  include: [`src/**/*.${name}.{test,spec}.{ts,tsx}`],
  provider: playwright({ actionTimeout: LOOK, contextOptions: { timezoneId: ZONE, ...screen } }),
});

// What runs in no page, Tailwind's and the router's build tools, and the libraries, which are never bundled
// ahead: vite.config.ts has the packages that they bring (librariesAsTheyStand).
const NOT_BUNDLED = new Set([
  '@tailwindcss/vite',
  '@tanstack/router-cli',
  'postcss',
  'tailwindcss',
  ...librariesOf(import.meta.dirname).map(({ name }) => name),
]);

/**
 * The unit tests, beside the code they test: `*.test.ts` in Node, for logic called with its
 * arguments, and in headless Chromium, for a component drawn with its props, `*.browser.test.tsx` on
 * a page with a mouse and `*.touch.test.tsx` on one with a touch screen. Those of the frontend's
 * tooling, `tests/support/*.test.ts`, run in Node too.
 * They have no backend: of the app's Vite config they take the plugins, the alias and the defines,
 * never its server, whose proxy would hand a request to whatever listens on the backend's port.
 * The suite runs whole and on one worker, and so takes no test suite lock.
 */
export default defineConfig({
  plugins: [noBackend, ...(appConfig.plugins ?? []).filter(withoutBackend)],
  resolve: appConfig.resolve,
  define: appConfig.define,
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
          include: TESTS,
          exclude: [PAGE_TESTS],
          testTimeout: TEST,
        },
      },
      {
        // Every package a page takes, bundled before the first test: one met later, on a cold cache as
        // the build's or in a new test, reloads the page under the tests that run, which fails them.
        optimizeDeps: {
          include: [
            ...Object.keys(dependencies).filter((name) => !NOT_BUNDLED.has(name)),
            'react/jsx-dev-runtime',
            'react-dom/client',
            'vitest-browser-react',
            'vitest-browser-react/pure',
            '@sinonjs/fake-timers',
          ],
          esbuildOptions: { plugins: [noTimersModule] },
        },
        test: {
          // The two below in one, for `--project`: they share a server and its bundled packages.
          name: 'chromium',
          include: [],
          setupFiles: ['./src/testing/setup.browser.ts'],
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
            testerHtmlPath: './src/testing/tester.html',
            commands,
            screenshotDirectory: `${RESULTS}/screenshots`,
            // `--browser.trace=retain-on-failure` keeps Playwright's trace of each failed test here.
            trace: { mode: 'off', tracesDir: `${RESULTS}/traces` },
            // A page's touch is its context's to have: turned on over CDP, it leaves the page no mouse.
            // It is no `isMobile` page: that one keeps showing as wide a part as its window was, and so
            // stands magnified, up to three times, once a test makes the window wider.
            instances: [chromium('browser'), chromium('touch', { hasTouch: true })],
          },
        },
      },
    ],
  },
});
