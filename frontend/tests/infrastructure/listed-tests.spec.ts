/**
 * The two variables of a red gate's measurement (tests/support/listed-tests.ts): a run lists the
 * tests that went red in it where DEV_FAILED_TESTS names a file, and executes the tests of such a
 * list alone where DEV_RERUN_TESTS names one. Pinned on nested Playwright runs of invented tests,
 * which take the module's own settings beside the detect-flakes mode's: no browser, no backend and no
 * test suite lock, so each takes seconds.
 */

import { spawnSync } from 'node:child_process';
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join, relative, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { expect, test } from '@playwright/test';
import { detectFlakes } from '../support/detect-flakes';
import ListedTestsReporter, { REPEATS } from '../support/listed-tests';

const FRONTEND = resolve(dirname(fileURLToPath(import.meta.url)), '../..');
const PLAYWRIGHT = join(FRONTEND, 'node_modules/@playwright/test');

// Outside the frontend, whose node_modules Playwright never transforms: every import absolute.
const PLAYWRIGHT_MODULE = JSON.stringify(join(PLAYWRIGHT, 'index.mjs'));

const CONFIG = `
import { existsSync } from 'node:fs';
import { defineConfig } from ${PLAYWRIGHT_MODULE};
import { detectFlakes } from ${JSON.stringify(join(FRONTEND, 'tests/support/detect-flakes.ts'))};
import { listedTests, rerunsListedTests } from ${JSON.stringify(join(FRONTEND, 'tests/support/listed-tests.ts'))};

const listed = listedTests();
const flakes = detectFlakes(!rerunsListedTests());

export default defineConfig({
  testDir: './tests',
  fullyParallel: true,
  workers: 1,
  retries: flakes.retries,
  failOnFlakyTests: flakes.failOnFlakyTests,
  repeatEach: listed.repeatEach,
  grep: listed.grep,
  reporter: [...flakes.reporters, ...listed.reporters, ['list'], ['json', { outputFile: 'results.json' }]],
  projects: [{ name: 'invented' }],
  globalSetup: existsSync('./setup.ts') ? './setup.ts' : undefined,
});
`;

// Red but where INVENTED_FIX is set: a red test costs a worker, so only two stay red past it.
const REDS = `
import { expect, test } from ${PLAYWRIGHT_MODULE};

const fails = () => expect('this').toBe('that');
const failsUnfixed = () => expect(process.env.INVENTED_FIX).toBe('in');

test('fails', fails);

test('fails too', failsUnfixed);

test('passes after its first attempt', ({}, testInfo) => {
  expect(testInfo.retry + testInfo.repeatEachIndex).toBeGreaterThan(0);
});

test.describe('Asking', () => {
  test('fails', failsUnfixed);

  test.describe('a question', { tag: '@outer' }, () => {
    test('shows a › b', { tag: ['@preview', '@inner'] }, failsUnfixed);

    for (const text of ['two words', '[x]', '^.*(a|b)+$', 'a.b/c \\\\d']) {
      test(\`fails on \${text}\`, failsUnfixed);
    }
  });
});
`;

// Each a name that a listed one's words are found in, or the other way round.
const GREENS = `
import { test } from ${PLAYWRIGHT_MODULE};

test('fails', () => {});

test('passes', () => {});

test('passes too', () => {});

test.describe('Asking', () => {
  test('passes', () => {});
});
`;

const FAILS = 'tests/reds.spec.ts › fails';
const FLAKY = 'tests/reds.spec.ts › passes after its first attempt';
const RED_NAMES = [
  FAILS,
  FLAKY,
  'tests/reds.spec.ts › Asking › fails',
  'tests/reds.spec.ts › Asking › a question › shows a › b',
  'tests/reds.spec.ts › Asking › a question › fails on two words',
  'tests/reds.spec.ts › Asking › a question › fails on [x]',
  'tests/reds.spec.ts › Asking › a question › fails on ^.*(a|b)+$',
  'tests/reds.spec.ts › Asking › a question › fails on a.b/c \\d',
];

const FAILS_TOO = 'tests/reds.spec.ts › fails too';
const PASSES = 'tests/shell/greens.spec.ts › passes';

const PYTESTS = 'tests/api/test_items.py::TestList::test_shows[a.spec.ts › b]';

interface JsonSuite {
  title: string;
  specs: { title: string; tests: { results: { status: string }[] }[] }[];
  suites?: JsonSuite[];
}

interface JsonReport {
  config: { workers: number };
  suites: JsonSuite[];
}

interface NestedRun {
  status: number | null;
  output: string;
  workers: number;
  /** Each executed test's outcomes, by its name, a repeat's and a retry's alike. */
  executed: Record<string, string[]>;
}

test.describe('The tests that went red', () => {
  let dir: string;
  let failedTests: string;

  test.beforeEach(() => {
    test.setTimeout(90_000);
    dir = mkdtempSync(join(tmpdir(), 'listed-tests-'));
    failedTests = join(dir, 'failed-tests.txt');
    mkdirSync(join(dir, 'tests/shell'), { recursive: true });
    write('package.json', '{ "type": "module" }\n');
    write('playwright.config.ts', CONFIG);
    write('tests/reds.spec.ts', REDS);
    write('tests/shell/greens.spec.ts', GREENS);
  });

  test.afterEach(() => {
    rmSync(dir, { recursive: true, force: true });
  });

  function write(name: string, text: string): string {
    const file = join(dir, name);
    writeFileSync(file, text);
    return file;
  }

  function playwright(cwd: string, args: string[], env: Record<string, string>) {
    const child = spawnSync(process.execPath, [join(PLAYWRIGHT, 'cli.js'), 'test', ...args], {
      cwd,
      // None of this run's: neither its worker's variables nor a CI's nor the driver's.
      env: { PATH: process.env.PATH, HOME: process.env.HOME, FORCE_COLOR: '0', DEV_FAILED_TESTS: failedTests, ...env },
      encoding: 'utf8',
      timeout: 60_000,
    });
    return { status: child.status, output: `${child.stdout}${child.stderr}` };
  }

  function run(args: string[], env: Record<string, string> = {}): NestedRun {
    const ended = playwright(dir, args, env);
    const report = JSON.parse(readFileSync(join(dir, 'results.json'), 'utf8')) as JsonReport;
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

  /** Runs a list of tests, on the test verb's own arguments. */
  function rerun(names: string[]): NestedRun {
    const list = write('rerun-tests.txt', names.map(name => `${name}\n`).join(''));
    const env = { DEV_RERUN_TESTS: list, INVENTED_FIX: 'in' };
    return run(['--workers=4', '--workers=1', '--pass-with-no-tests'], env);
  }

  function listed(): string[] {
    const text = readFileSync(failedTests, 'utf8');
    expect(text === '' || text.endsWith('\n')).toBe(true);
    return text.split('\n').slice(0, -1);
  }

  test('are listed once each, beside what another statement wrote, on several workers', () => {
    write('failed-tests.txt', `${PYTESTS}\n`);

    const nested = run(['--workers=2']);

    expect(nested.status, nested.output).toBe(1);
    // The flaky one is listed as one that passed only on a retry.
    expect(nested.executed[FLAKY]).toEqual(['failed', 'passed']);
    const [first, ...added] = listed();
    expect(first).toBe(PYTESTS);
    expect(added.sort()).toEqual([...RED_NAMES, FAILS_TOO].sort());
  });

  test('leave an empty file where there are none', () => {
    const nested = run(['greens']);

    expect(nested.status, nested.output).toBe(0);
    expect(listed()).toEqual([]);
  });

  const BREAKS = [
    { broke: 'a spec that does not load', name: 'tests/shell/broken.spec.ts', text: "import './no-such-module';\n" },
    {
      broke: 'a setup that failed',
      name: 'setup.ts',
      text: "export default () => {\n  throw new Error('The server is down');\n};\n",
    },
    {
      broke: 'an error tied to no test',
      name: 'tests/shell/worker.spec.ts',
      text: `
import { test as base } from ${PLAYWRIGHT_MODULE};

const test = base.extend({
  server: [async ({}, use) => {
    await use();
    throw new Error('The server did not stop');
  }, { scope: 'worker', auto: true }],
});

test('passes', () => {});
`,
    },
  ];
  for (const { broke, name, text } of BREAKS) {
    test(`leave no file after ${broke}`, () => {
      write(name, text);

      const nested = run(['shell']);

      expect(nested.status, nested.output).toBe(1);
      expect(existsSync(failedTests), nested.output).toBe(false);
    });
  }

  test('leave no file after a run that was interrupted', () => {
    const reporter = new ListedTestsReporter({ failedTests });

    reporter.onEnd({ status: 'interrupted', startTime: new Date(), duration: 0 });

    expect(existsSync(failedTests)).toBe(false);
  });

  test('run again alone, five times each on one worker, and none is retried', () => {
    const nested = rerun([...RED_NAMES, PASSES]);

    expect(nested.status, nested.output).toBe(1);
    expect(nested.workers).toBe(1);
    const passed = Array<string>(REPEATS).fill('passed');
    expect(nested.executed).toEqual({
      ...Object.fromEntries([...RED_NAMES, PASSES].map(name => [name, passed])),
      [FAILS]: Array<string>(REPEATS).fill('failed'),
      [FLAKY]: ['failed', ...passed.slice(1)],
    });
    expect(listed().sort()).toEqual([FAILS, FLAKY]);
    expect(REPEATS).toBe(5);
  });

  test('are skipped and named where the tree does not have them, the other suite’s without a word', () => {
    const gone = [
      'tests/shell/greens.spec.ts › Asking › passes too',
      'tests/shell/gone.spec.ts › passes',
      'tests/shell/greens.spec.ts › pass',
    ];

    const nested = rerun([gone[0], PASSES, PYTESTS, gone[1], gone[2]]);

    expect(nested.status, nested.output).toBe(0);
    expect(nested.executed).toEqual({ [PASSES]: Array(REPEATS).fill('passed') });
    expect(listed()).toEqual([]);
    expect(nested.output).toContain(
      gone.map(name => `  SKIPPED ${name} - not in this tree\n`).join('') +
        "  🔂 1 of Playwright's 4 listed tests ran, 5 times each and never retried."
    );
    expect(nested.output).not.toContain('test_items.py');
  });

  for (const { left, name } of [
    { left: 'one the tree does not have', name: 'tests/shell/gone.spec.ts › passes' },
    { left: 'one of the other suite', name: PYTESTS },
  ]) {
    test(`pass with nothing to execute: ${left}`, () => {
      const nested = rerun([name]);

      expect(nested.status, nested.output).toBe(0);
      expect(nested.executed).toEqual({});
      expect(listed()).toEqual([]);
    });
  }

  test('are this suite’s own by its config, which lists the reds and takes a list', () => {
    const { file, titlePath } = test.info();
    const name = [relative(FRONTEND, file), ...titlePath.slice(1)].join(' › ');
    const list = write('rerun-tests.txt', `${name}\ntests/shell/gone.spec.ts › passes\n`);

    // Names the tests the run would execute, and executes none.
    const nested = playwright(FRONTEND, ['--list', '--pass-with-no-tests'], { DEV_RERUN_TESTS: list });

    expect(nested.status, nested.output).toBe(0);
    expect(nested.output).toContain(`Total: ${REPEATS} tests in 1 file`);
    expect(nested.output).toContain("🔂 1 of Playwright's 2 listed tests ran");
    expect(listed()).toEqual([]);
  });

  test('run again outside the detect-flakes mode', () => {
    process.env.DEV_RERUN_TESTS = failedTests;
    try {
      expect(detectFlakes()).toEqual({ retries: 0, failOnFlakyTests: false, reporters: [] });
    } finally {
      delete process.env.DEV_RERUN_TESTS;
    }
  });
});
