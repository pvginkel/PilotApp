import type { DepOptimizationOptions, Plugin, PluginOption } from 'vite';
import { defineConfig } from 'vitest/config';
import { playwright } from '@vitest/browser-playwright';
import type { BrowserInstanceOption } from 'vitest/node';
import { dependencies } from './package.json';
import appConfig from './vite.config';
import { desktopScreen, emulateMedia, finger, freshPage, refuseClipboard } from './src/testing/commands';
import { listedTests } from './src/testing/listed-tests';

// The zone the tests read their clocks in, Node's and the browser's.
const ZONE = 'Europe/Amsterdam';

// Beside Playwright's own: git and the image's build leave the folder out, and the run loop's driver
// keeps what a red gate wrote in it.
const RESULTS = 'test-results/unit';

// How long a page may take to start, in milliseconds. It starts as fast as the node lets it, and past
// this the run ends red with no test run. Vitest's own minute was outlasted once, on a node that ran
// several suites: a first start, as each of CI's is, bundles the packages beside it, which with four
// suites side by side took a page from under a second to nine.
const START = 300_000;

// The tests that went red, listed where DEV_FAILED_TESTS names a file, and run again alone where
// DEV_RERUN_TESTS names such a list.
const listed = listedTests();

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
// does not load.
const TESTS = 'src/**/*.{test,spec}.{ts,tsx}';
const PAGE_TESTS = 'src/**/*.{browser,touch}.{test,spec}.{ts,tsx}';
const pageOf = (file: string): string | undefined => /^src\/.*\.(browser|touch)\.(?:test|spec)\.tsx?$/.exec(file)?.[1];

// The tests of Playwright's own tooling stand in its folder, whose specs it tells by their `.spec.ts`.
const TOOLING_TESTS = 'tests/**/*.test.{ts,tsx}';
const isTooling = (file: string): boolean => file.startsWith('tests/');

/**
 * Chromium with the pages of a project's own, which takes the tests that have its name before their
 * `.test`. Its files stand here alone: an instance that is given none takes the parent's, which has none.
 */
const chromium = (name: 'browser' | 'touch', screen: { hasTouch?: boolean } = {}): BrowserInstanceOption => ({
  browser: 'chromium',
  name,
  include: listed.files?.filter((file) => pageOf(file) === name) ?? [`src/**/*.${name}.{test,spec}.{ts,tsx}`],
  provider: playwright({ actionTimeout: 5_000, contextOptions: { timezoneId: ZONE, ...screen } }),
});

// What runs in no page: Tailwind's and the router's build tools.
const BUILD_ONLY = new Set(['@tailwindcss/vite', '@tanstack/router-cli', 'postcss', 'tailwindcss']);

/**
 * Gives a page Node's `timers` as a module with nothing in it, which the clock's library
 * (src/testing/clock.ts) asks for: Vite's own stand-in for a module of Node's writes a warning into the
 * run at each look of the library's at it.
 */
const noTimersModule: NonNullable<DepOptimizationOptions['esbuildOptions']>['plugins'] = [
  {
    name: 'no-timers-module',
    setup(build) {
      build.onResolve({ filter: /^timers(\/promises)?$/ }, ({ path }) => ({ path, namespace: 'empty' }));
      build.onLoad({ filter: /./, namespace: 'empty' }, () => ({ contents: '' }));
    },
  },
];

/**
 * The unit tests, beside the code they test: `*.test.ts` in Node, for logic called with its
 * arguments, and in headless Chromium, for a component drawn with its props, `*.browser.test.tsx` on
 * a page with a mouse and `*.touch.test.tsx` on one with a touch screen.
 * Those of Playwright's tooling, `tests/support/*.test.ts`, run in Node, in a project of their own.
 * They have no backend: of the app's Vite config they take the plugins, the alias and the defines,
 * never its server, whose proxy would hand a request to whatever listens on the backend's port.
 */
export default defineConfig({
  plugins: [noBackend, ...(appConfig.plugins ?? []).filter(withoutBackend)],
  resolve: appConfig.resolve,
  define: appConfig.define,
  test: {
    // Chromium's tests open a port on the loopback alone: open to the network, Vitest turns off CDP and its writes.
    api: { host: '127.0.0.1' },
    // The suite takes no test suite lock, so it keeps to Playwright's four on the node it shares.
    maxWorkers: 4,
    ...listed.settings,
    attachmentsDir: `${RESULTS}/attachments`,
    projects: [
      {
        test: {
          name: 'unit',
          environment: 'node',
          env: { TZ: ZONE },
          include: listed.files?.filter((file) => pageOf(file) === undefined && !isTooling(file)) ?? [TESTS],
          exclude: [PAGE_TESTS],
        },
      },
      {
        test: {
          name: 'tooling',
          environment: 'node',
          include: listed.files?.filter(isTooling) ?? [TOOLING_TESTS],
          setupFiles: ['./tests/support/tooling-setup.ts'],
          // How many of a file's nested runs go at once, each some Node processes of its own.
          maxConcurrency: 2,
          // A nested run is seconds alone, and a node loaded by other environments has taken one past a minute.
          testTimeout: 240_000,
        },
      },
      {
        // Every package a page takes, bundled before the first test: one met later, on a cold cache as
        // CI's or in a new test, reloads the page under the tests that run, which fails them.
        optimizeDeps: {
          include: [
            ...Object.keys(dependencies).filter((name) => !BUILD_ONLY.has(name)),
            'react/jsx-dev-runtime',
            'react-dom/client',
            'vitest-browser-react',
            'vitest-browser-react/pure',
            '@sinonjs/fake-timers',
          ],
          esbuildOptions: { plugins: noTimersModule },
        },
        test: {
          // The two below in one, for `--project`: they share a server and its bundled packages.
          name: 'chromium',
          include: [],
          setupFiles: ['./src/testing/setup.browser.ts'],
          // A test file's own page in it, the second half of the start, which Vitest takes from here alone.
          env: { VITEST_BROWSER_IFRAME_TIMEOUT: String(START) },
          // Vitest's own is 1 s, which a node loaded by other environments outlasts.
          expect: { poll: { timeout: 5_000 } },
          browser: {
            enabled: true,
            headless: true,
            connectTimeout: START,
            // The suite's window; a test sizes its own with page.viewport().
            viewport: { width: 1280, height: 720 },
            testerHtmlPath: './src/testing/tester.html',
            commands: { desktopScreen, emulateMedia, finger, freshPage, refuseClipboard },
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
