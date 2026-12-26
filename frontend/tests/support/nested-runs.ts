/**
 * Nested Playwright runs of a tree of invented tests, for the proofs of what a run lists, runs again
 * and selects (tests/infrastructure/listed-tests.spec.ts and selected-tests.spec.ts). Their config
 * takes those modules' own settings beside the detect-flakes mode's: no browser, no backend and no
 * test suite lock, so each takes seconds.
 */

import { spawnSync } from 'node:child_process';
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { expect } from '@playwright/test';

export const FRONTEND = resolve(dirname(fileURLToPath(import.meta.url)), '../..');
const PLAYWRIGHT = join(FRONTEND, 'node_modules/@playwright/test');

// A tree is outside the frontend, whose node_modules Playwright never transforms: every import absolute.
/** What an invented spec imports `test` from, as its source writes it. */
export const PLAYWRIGHT_MODULE = JSON.stringify(join(PLAYWRIGHT, 'index.mjs'));

const support = (name: string) => JSON.stringify(join(FRONTEND, `tests/support/${name}.ts`));

const CONFIG = `
import { existsSync } from 'node:fs';
import { defineConfig } from ${PLAYWRIGHT_MODULE};
import { detectFlakes } from ${support('detect-flakes')};
import { listedTests, rerunsListedTests } from ${support('listed-tests')};
import { selectedTests } from ${support('selected-tests')};

const listed = listedTests();
const selected = selectedTests();
const flakes = detectFlakes(!rerunsListedTests());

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
  status: number | null;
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

export function playwright(cwd: string, args: string[], env: Record<string, string>): EndedRun {
  const child = spawnSync(process.execPath, [join(PLAYWRIGHT, 'cli.js'), 'test', ...args], {
    cwd,
    // None of this run's: neither its worker's variables nor a CI's nor the driver's.
    env: { PATH: process.env.PATH, HOME: process.env.HOME, FORCE_COLOR: '0', ...env },
    encoding: 'utf8',
    timeout: 60_000,
  });
  return { status: child.status, output: `${child.stdout}${child.stderr}` };
}

/** A tree of invented specs, whose runs list their reds in `failedTests`. */
export class InventedTree {
  readonly dir = mkdtempSync(join(tmpdir(), 'nested-runs-'));
  readonly failedTests = join(this.dir, 'failed-tests.txt');

  constructor(specs: Record<string, string>) {
    this.write('package.json', '{ "type": "module" }\n');
    this.write('playwright.config.ts', CONFIG);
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

  remove(): void {
    rmSync(this.dir, { recursive: true, force: true });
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

  run(args: string[], env: Record<string, string> = {}): NestedRun {
    const ended = playwright(this.dir, args, { DEV_FAILED_TESTS: this.failedTests, ...env });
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

  /** The tests that the last run listed. */
  listed(): string[] {
    const text = readFileSync(this.failedTests, 'utf8');
    expect(text === '' || text.endsWith('\n')).toBe(true);
    return text.split('\n').slice(0, -1);
  }
}
