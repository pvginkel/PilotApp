/**
 * The two variables of a red gate's measurement (listed-tests.ts): a run lists the tests that went red
 * in it where DEV_FAILED_TESTS names a file, and executes the tests of such a list alone where
 * DEV_RERUN_TESTS names one. What takes a name or a run as its argument is called with invented ones
 * (invented-suite.ts), and what Playwright makes of the module is pinned on nested runs (nested-runs.ts).
 */

import { existsSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import type { FullResult } from '@playwright/test/reporter';
import { afterEach, beforeEach, describe, expect, test, vi, type TestContext } from 'vitest';
import { detectFlakes } from './detect-flakes';
import { begun, inventedTest, type InventedTest } from './invented-suite';
import ListedTestsReporter, { FRONTEND as LISTED_UNDER, listedTests, REPEATS } from './listed-tests';
import { FRONTEND, InventedTree, LISTS_ARGS, playwright, PLAYWRIGHT_MODULE } from './nested-runs';

// Two are red, and with INVENTED_FIX set one alone, in the first of its repeats: a red test costs a worker.
const REDS = `
import { expect, test } from ${PLAYWRIGHT_MODULE};

test('opens', () => {});

test('opens too', () => {});

test('passes after its first attempt', ({}, testInfo) => {
  expect(testInfo.retry + testInfo.repeatEachIndex).toBeGreaterThan(0);
});

test.describe('Asking', () => {
  test('opens', () => {});

  test.describe('a question', { tag: '@outer' }, () => {
    test('shows a › b', { tag: ['@preview', '@inner'] }, () => {
      expect(process.env.INVENTED_FIX).toBe('in');
    });

    for (const text of ['two words', '[x]', '^.*(a|b)+$', 'a.b/c \\\\d']) {
      test(\`shows \${text}\`, () => {});
    }
  });
});
`;

// Each a name that a listed one's words are found in, or the other way round.
const GREENS = `
import { test } from ${PLAYWRIGHT_MODULE};

test('opens', () => {});

test('passes', () => {});

test('passes too', () => {});

test.describe('Asking', () => {
  test('passes', () => {});
});
`;

/** These names of this suite's as a list has them. */
const inList = (names: string[]): string[] => names.map((name) => `apps/projects/frontend/${name}`);

const FLAKY = 'tests/reds.spec.ts › passes after its first attempt';
const FAILS = 'tests/reds.spec.ts › Asking › a question › shows a › b';
const PASSES = 'tests/shell/greens.spec.ts › passes';

// Each with a sign that a pattern reads as more than itself, or with another one's words.
const PASS_FIXED = [
  FAILS,
  'tests/reds.spec.ts › opens',
  'tests/reds.spec.ts › Asking › opens',
  'tests/reds.spec.ts › Asking › a question › shows two words',
  'tests/reds.spec.ts › Asking › a question › shows [x]',
  'tests/reds.spec.ts › Asking › a question › shows ^.*(a|b)+$',
  'tests/reds.spec.ts › Asking › a question › shows a.b/c \\d',
  PASSES,
];

const GONE = inList([
  'tests/shell/greens.spec.ts › Asking › passes too',
  'tests/shell/gone.spec.ts › passes',
  'tests/shell/greens.spec.ts › pass',
]);
// One as the output prints it, which a list does not have, one with half a folder, and one beside the root's suite.
const OF_NO_SUITE = [PASSES, `frontend/${PASSES}`, 'scripts/test_a.py::test_passes'];
const SKIPPED = [
  ...GONE.map((name) => `  SKIPPED ${name} - not in this tree\n`),
  ...OF_NO_SUITE.map((name) => `  SKIPPED ${name} - under no suite's folder\n`),
].join('');

// The backend's suite's, and the unit suite's two: one beside the app's code, and one of the tooling's.
const PYTESTS = 'apps/projects/backend/tests/api/test_items.py::TestList::test_shows[a.spec.ts › b]';
const UNIT_TESTS = 'apps/projects/frontend/src/lib/links.test.ts > Links in text > shows a.spec.ts › b';
const TOOLING_TESTS = 'apps/projects/frontend/tests/support/links.test.ts > Links in text > shows a.spec.ts › b';
// Another app's, of a test that this one has too.
const ANOTHER_APPS = `apps/core/frontend/${PASSES}`;
// The root's.
const ROOTS = 'scripts/tests/test_a_script.py::test_shows[a.spec.ts › b]';

describe('The tests that went red', () => {
  let dir: string;
  let failedTests: string;

  beforeEach(() => {
    dir = mkdtempSync(join(tmpdir(), 'listed-tests-'));
    failedTests = join(dir, 'failed-tests.txt');
  });

  afterEach(() => {
    vi.unstubAllEnvs();
    rmSync(dir, { recursive: true });
  });

  /** Lists the reds of a run of these tests. */
  function end(tests: InventedTest[], status: FullResult['status']): void {
    const reporter = new ListedTestsReporter({ failedTests });
    reporter.onBegin(...begun(tests));
    reporter.onEnd({ status, startTime: new Date(), duration: 0 });
  }

  test('are listed by their names, a repeated one once', () => {
    end(
      [
        inventedTest('tests/shell/ask.spec.ts', ['opens'], 'unexpected'),
        inventedTest('tests/shell/ask.spec.ts', ['opens'], 'unexpected'),
        inventedTest('tests/shell/ask.spec.ts', [['Asking', '@outer'], 'a question', ['shows a › b', '@core']], 'unexpected'),
        inventedTest('tests/shell/ask.spec.ts', ['passes on a retry'], 'flaky'),
        inventedTest('tests/shell/ask.spec.ts', ['passes'], 'expected'),
        inventedTest('tests/shell/ask.spec.ts', ['waits'], 'skipped'),
      ],
      'failed',
    );

    expect(readFileSync(failedTests, 'utf8')).toBe(
      'apps/projects/frontend/tests/shell/ask.spec.ts › opens\n' +
        'apps/projects/frontend/tests/shell/ask.spec.ts › Asking › a question › shows a › b\n' +
        'apps/projects/frontend/tests/shell/ask.spec.ts › passes on a retry\n',
    );
  });

  test('begin with the folder that the suite’s component has', () => {
    const components = readFileSync(join(FRONTEND, '../../../.kubecoder/project.yaml'), 'utf8');

    const [, folder] = /^ {2}projects:frontend:\n(?:(?: {4}.*)?\n)*? {4}cwd: (.+)$/m.exec(components)!;

    expect(LISTED_UNDER).toBe(`${folder}/`);
  });

  test('leave an empty file where there are none', () => {
    end([inventedTest('tests/shell/ask.spec.ts', ['passes']), inventedTest('tests/shell/ask.spec.ts', ['waits'], 'skipped')], 'passed');

    expect(readFileSync(failedTests, 'utf8')).toBe('');
  });

  test('leave no file after a run that was interrupted', () => {
    end([inventedTest('tests/shell/ask.spec.ts', ['opens'], 'unexpected')], 'interrupted');

    expect(existsSync(failedTests)).toBe(false);
  });

  for (const { left, name } of [
    { left: 'one the tree does not have', name: GONE[1] },
    { left: 'one of the backend’s suite', name: PYTESTS },
    { left: 'one of the unit suite', name: UNIT_TESTS },
    { left: 'one of the unit suite’s tooling', name: TOOLING_TESTS },
    { left: 'another app’s', name: ANOTHER_APPS },
    { left: 'the root’s', name: ROOTS },
    { left: 'one of no suite’s', name: PASSES },
  ]) {
    test(`leave nothing to execute: ${left}`, () => {
      const list = join(dir, 'rerun-tests.txt');
      writeFileSync(list, `${name}\n`);
      vi.stubEnv('DEV_RERUN_TESTS', list);

      const { grep } = listedTests();

      // The second is of the spec and the title that the other suites' names have in theirs.
      for (const { grepped } of [inventedTest('tests/shell/greens.spec.ts', ['passes']), inventedTest('tests/a.spec.ts', ['b'])]) {
        expect(grepped).not.toMatch(grep!);
      }
    });
  }

  test('run again outside the detect-flakes mode', () => {
    vi.stubEnv('DEV_RERUN_TESTS', failedTests);

    expect(detectFlakes()).toEqual({ retries: 0, failOnFlakyTests: false, reporters: [] });
  });
});

describe.concurrent('The tests that went red in a run of Playwright’s', () => {
  const invented = (context: TestContext, more: Record<string, string> = {}) =>
    new InventedTree(context, { 'tests/reds.spec.ts': REDS, 'tests/shell/greens.spec.ts': GREENS, ...more });

  function rerun(tree: InventedTree, names: string[]) {
    return tree.run(LISTS_ARGS, { DEV_RERUN_TESTS: tree.writeLines('rerun-tests.txt', names), INVENTED_FIX: 'in' });
  }

  test('are listed once each, beside what another statement wrote, on several workers', async (context) => {
    const tree = invented(context);
    tree.writeLines('failed-tests.txt', [PYTESTS]);

    // The mode's reruns less one, each a worker's start.
    const nested = await tree.run(['--workers=2', '--retries=1']);

    expect(nested.status, nested.output).toBe(1);
    // The flaky one is listed as one that passed only on a retry.
    expect(nested.executed[FLAKY], nested.output).toEqual(['failed', 'passed']);
    const [first, ...added] = tree.listed() ?? [];
    expect(first).toBe(PYTESTS);
    expect(added.sort()).toEqual(inList([FAILS, FLAKY]));
  });

  const BREAKS = [
    {
      broke: 'a setup that failed',
      runs: 'greens',
      name: 'setup.ts',
      text: "export default () => {\n  throw new Error('The server is down');\n};\n",
    },
    {
      broke: 'an error tied to no test',
      runs: 'worker',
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
  for (const { broke, runs, name, text } of BREAKS) {
    test(`leave no file after ${broke}`, async (context) => {
      const tree = invented(context, { [name]: text });

      const nested = await tree.run([runs]);

      expect(nested.status, nested.output).toBe(1);
      expect(nested.output).toContain('The server ');
      expect(tree.listed(), nested.output).toBeNull();
    });
  }

  test('leave no file after a spec that does not load, and are not said to be gone', async (context) => {
    const tree = invented(context, { 'tests/shell/broken.spec.ts': "import './no-such-module';\n" });

    const nested = await rerun(tree, inList([PASSES]));

    expect(nested.status, nested.output).toBe(1);
    expect(nested.output).toContain('no-such-module');
    expect(nested.output).not.toContain('SKIPPED');
    expect(nested.output).not.toContain('listed tests ran');
    expect(tree.listed()).toBeNull();
  });

  test('run again alone, five times each on one worker, and none is retried', async (context) => {
    const tree = invented(context);

    const nested = await rerun(tree, [...inList([FLAKY, ...PASS_FIXED]), ...GONE, ...OF_NO_SUITE]);

    expect(nested.status, nested.output).toBe(1);
    expect(nested.workers).toBe(1);
    const passed = Array<string>(REPEATS).fill('passed');
    expect(nested.executed, nested.output).toEqual({
      [FLAKY]: ['failed', ...passed.slice(1)],
      ...Object.fromEntries(PASS_FIXED.map((name) => [name, passed])),
    });
    expect(tree.listed()).toEqual(inList([FLAKY]));
    expect(REPEATS).toBe(5);
    expect(nested.output).toContain(`${SKIPPED}  🔂 9 of Playwright's 12 listed tests ran, 5 times each and never retried.`);
  });

  test('run again by the very list that a run left', async (context) => {
    const tree = invented(context);
    await tree.run(['--grep=shows a › b']);
    const listed = tree.listed()!;
    expect(listed).toEqual(inList([FAILS]));
    rmSync(tree.failedTests);

    // Without INVENTED_FIX, so that it is as red as it was.
    const nested = await tree.run(LISTS_ARGS, { DEV_RERUN_TESTS: tree.writeLines('rerun-tests.txt', listed) });

    expect(nested.executed, nested.output).toEqual({ [FAILS]: Array<string>(REPEATS).fill('failed') });
    expect(tree.listed()).toEqual(listed);
  });

  test('pass with nothing to execute: what the tree does not have or no suite has is skipped and named, the other suites’ without a word', async (context) => {
    const tree = invented(context);

    const nested = await rerun(tree, [GONE[0], PYTESTS, GONE[1], UNIT_TESTS, TOOLING_TESTS, ANOTHER_APPS, ROOTS, GONE[2], ...OF_NO_SUITE]);

    expect(nested.status, nested.output).toBe(0);
    expect(nested.executed).toEqual({});
    expect(tree.listed()).toEqual([]);
    expect(nested.output).toContain(`${SKIPPED}  🔂 0 of Playwright's 3 listed tests ran, 5 times each and never retried.`);
    expect(nested.output).not.toContain('test_items.py');
    expect(nested.output).not.toContain('links.test.ts');
    expect(nested.output).not.toContain('apps/core/');
    expect(nested.output).not.toContain('test_a_script.py');
  });

  test('are the suite’s own by its config, which lists the reds and takes a list', async (context) => {
    const tree = invented(context);
    const list = tree.writeLines(
      'rerun-tests.txt',
      inList([
        // Any test of the suite's.
        'tests/infrastructure/test-suite-lock.spec.ts › The test suite lock › is held by this run, taken in its runner',
        'tests/shell/gone.spec.ts › passes',
      ]),
    );

    // Names the tests the run would execute, and executes none.
    const nested = await playwright(FRONTEND, ['--list', '--pass-with-no-tests'], {
      DEV_RERUN_TESTS: list,
      DEV_FAILED_TESTS: tree.failedTests,
      ...tree.reportInTree,
    });

    expect(nested.status, nested.output).toBe(0);
    expect(nested.output).toContain(`Total: ${REPEATS} tests in 1 file`);
    expect(nested.output).toContain("🔂 1 of Playwright's 2 listed tests ran");
    expect(tree.listed()).toEqual([]);
  });
});
