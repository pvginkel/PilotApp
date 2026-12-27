/**
 * Nested Playwright runs of a tree of invented tests, for the proofs of what a run lists, runs again
 * and selects (listed-tests.test.ts, selected-tests.test.ts, detect-flakes.test.ts). Their config
 * takes those modules' own settings beside the detect-flakes mode's: no browser, no backend and no
 * test suite lock, so each takes seconds.
 */

import { execFile } from 'node:child_process';
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import type { TestContext } from 'vitest';

export const FRONTEND = resolve(import.meta.dirname, '../..');
const PLAYWRIGHT = join(FRONTEND, 'node_modules/@playwright/test');

// How long a nested run may take, in milliseconds. It is there for one that hangs, under the project's
// testTimeout (vitest.config.ts) so that the run says so itself: seconds alone, a run has taken over a
// minute on a loaded node.
const RUN_LIMIT = 200_000;

// A tree is outside the frontend, whose node_modules Playwright never transforms: every import absolute.
/** What an invented spec imports `test` from, as its source writes it. */
export const PLAYWRIGHT_MODULE = JSON.stringify(join(PLAYWRIGHT, 'index.mjs'));

const support = (name: string) => JSON.stringify(join(FRONTEND, `tests/support/${name}.ts`));

/** The invented suite's config, whose detect-flakes mode reruns the failing tests under a cap of `cap`. */
const configOf = (cap: number) => `
import { existsSync } from 'node:fs';
import { defineConfig } from ${PLAYWRIGHT_MODULE};
import { detectFlakes } from ${support('detect-flakes')};
import { listedTests, rerunsListedTests } from ${support('listed-tests')};
import { selectedTests } from ${support('selected-tests')};

const listed = listedTests();
const selected = selectedTests();
const flakes = detectFlakes(!rerunsListedTests(), ${cap});

export default defineConfig({
  testDir: './tests',
  fullyParallel: true,
  workers: 1,
  retries: flakes.retries,
  failOnFlakyTests: flakes.failOnFlakyTests,
  repeatEach: listed.repeatEach,
  grep: listed.grep ?? selected.grep,
  reporter: [
    ...flakes.reporters,
    ...listed.reporters,
    ...selected.reporters,
    ['list'],
    ['json', { outputFile: 'results.json' }],
  ],
  projects: [{ name: 'invented' }],
  globalSetup: existsSync('./setup.ts') ? './setup.ts' : undefined,
});
`;

interface JsonSuite {
  title: string;
  specs: { title: string; tests: { results: { status: string }[] }[] }[];
  suites?: JsonSuite[];
}

interface JsonReport {
  config: { workers: number };
  suites: JsonSuite[];
}

interface EndedRun {
  status: number;
  output: string;
}

interface NestedRun extends EndedRun {
  workers: number;
  /** Each executed test's outcomes, by its name, a repeat's and a retry's alike. */
  executed: Record<string, string[]>;
}

/** The arguments of the test verb's run of a list of tests alone. */
export const LISTS_ARGS = ['--workers=4', '--workers=1', '--pass-with-no-tests'];

/** The arguments of the test verb's run of a selection. */
export const SELECTIONS_ARGS = ['--workers=4', '--pass-with-no-tests'];

/** Runs Playwright to its end. A run that was cut off or did not start has no result, and is an error. */
export function playwright(cwd: string, args: string[], env: Record<string, string>): Promise<EndedRun> {
  return new Promise((ended, failed) => {
    execFile(
      process.execPath,
      [join(PLAYWRIGHT, 'cli.js'), 'test', ...args],
      {
        cwd,
        // None of this run's: neither its worker's variables nor a CI's nor the driver's.
        env: { PATH: process.env.PATH, HOME: process.env.HOME, FORCE_COLOR: '0', ...env },
        timeout: RUN_LIMIT,
        killSignal: 'SIGKILL',
        maxBuffer: Infinity,
      },
      (error, stdout, stderr) => {
        const output = `${stdout}${stderr}`;
        if (error?.killed) {
          failed(new Error(`The nested run was cut off after ${RUN_LIMIT / 1000} s, which a run that hangs takes, or a node loaded past use. Its output so far:\n${output}`));
        } else if (error && typeof error.code !== 'number') {
          failed(new Error(`The nested run did not end by itself (${error.signal ?? error.message}). Its output so far:\n${output}`));
        } else {
          ended({ status: error ? Number(error.code) : 0, output });
        }
      },
    );
  });
}

/** The test's own tree of invented specs, whose runs list their reds in `failedTests`. */
export class InventedTree {
  readonly dir = mkdtempSync(join(tmpdir(), 'nested-runs-'));
  readonly failedTests = join(this.dir, 'failed-tests.txt');

  constructor({ onTestFinished }: TestContext, specs: Record<string, string>, { cap = 10 } = {}) {
    onTestFinished(() => rmSync(this.dir, { recursive: true, force: true }));
    this.write('package.json', '{ "type": "module" }\n');
    this.write('playwright.config.ts', configOf(cap));
    for (const [name, text] of Object.entries(specs)) {
      this.write(name, text);
    }
  }

  /**
   * The variable that keeps the HTML report of a run of the suite's own config in this tree. Without
   * it every such run empties and writes `playwright-report/`, and one fails on a file that another,
   * on a worker beside it, has just removed.
   */
  get reportInTree(): Record<string, string> {
    return { PLAYWRIGHT_HTML_OUTPUT_DIR: join(this.dir, 'playwright-report') };
  }

  write(name: string, text: string): string {
    const file = join(this.dir, name);
    mkdirSync(dirname(file), { recursive: true });
    writeFileSync(file, text);
    return file;
  }

  /** Writes a file of names or paths, one a line, as the driver does. */
  writeLines(name: string, lines: string[]): string {
    return this.write(name, lines.map(line => `${line}\n`).join(''));
  }

  async run(args: string[], env: Record<string, string> = {}): Promise<NestedRun> {
    const ended = await playwright(this.dir, args, { DEV_FAILED_TESTS: this.failedTests, ...env });
    const report = JSON.parse(readFileSync(join(this.dir, 'results.json'), 'utf8')) as JsonReport;
    const executed: Record<string, string[]> = {};
    const walk = (suite: JsonSuite, titles: string[]) => {
      const path = [...titles, suite.title];
      for (const spec of suite.specs) {
        const outcomes = (executed[[...path, spec.title].join(' › ')] ??= []);
        outcomes.push(...spec.tests.flatMap(t => t.results.map(result => result.status)));
      }
      suite.suites?.forEach(child => walk(child, path));
    };
    report.suites.forEach(suite => walk({ ...suite, title: `tests/${suite.title}` }, []));
    return { ...ended, workers: report.config.workers, executed };
  }

  /** The tests that the last run listed, or null where there is no list. */
  listed(): string[] | null {
    return existsSync(this.failedTests) ? readFileSync(this.failedTests, 'utf8').split('\n').slice(0, -1) : null;
  }
}
