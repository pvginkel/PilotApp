/**
 * The two variables of a red gate's measurement (tests/support/listed-tests.ts): a run lists the
 * tests that went red in it where DEV_FAILED_TESTS names a file, and executes the tests of such a
 * list alone where DEV_RERUN_TESTS names one. Pinned on nested runs of invented tests
 * (tests/support/nested-runs.ts).
 */

import { existsSync } from 'node:fs';
import { relative } from 'node:path';
import { expect, test } from '@playwright/test';
import { detectFlakes } from '../support/detect-flakes';
import ListedTestsReporter, { REPEATS } from '../support/listed-tests';
import { FRONTEND, InventedTree, LISTS_ARGS, playwright, PLAYWRIGHT_MODULE } from '../support/nested-runs';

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
const UNIT_TESTS = 'src/lib/links.test.ts > Links in text > shows a.spec.ts › b';

test.describe('The tests that went red', () => {
  let tree: InventedTree;

  test.beforeEach(() => {
    test.setTimeout(90_000);
    tree = new InventedTree({ 'tests/reds.spec.ts': REDS, 'tests/shell/greens.spec.ts': GREENS });
  });

  test.afterEach(() => {
    tree.remove();
  });

  function rerun(names: string[]) {
    return tree.run(LISTS_ARGS, { DEV_RERUN_TESTS: tree.writeLines('rerun-tests.txt', names), INVENTED_FIX: 'in' });
  }

  test('are listed once each, beside what another statement wrote, on several workers', () => {
    tree.writeLines('failed-tests.txt', [PYTESTS]);

    const nested = tree.run(['--workers=2']);

    expect(nested.status, nested.output).toBe(1);
    // The flaky one is listed as one that passed only on a retry.
    expect(nested.executed[FLAKY]).toEqual(['failed', 'passed']);
    const [first, ...added] = tree.listed();
    expect(first).toBe(PYTESTS);
    expect(added.sort()).toEqual([...RED_NAMES, FAILS_TOO].sort());
  });

  test('leave an empty file where there are none', () => {
    const nested = tree.run(['greens']);

    expect(nested.status, nested.output).toBe(0);
    expect(tree.listed()).toEqual([]);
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
      tree.write(name, text);

      const nested = tree.run(['shell']);

      expect(nested.status, nested.output).toBe(1);
      expect(existsSync(tree.failedTests), nested.output).toBe(false);
    });
  }

  test('leave no file after a run that was interrupted', () => {
    const reporter = new ListedTestsReporter({ failedTests: tree.failedTests });

    reporter.onEnd({ status: 'interrupted', startTime: new Date(), duration: 0 });

    expect(existsSync(tree.failedTests)).toBe(false);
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
    expect(tree.listed().sort()).toEqual([FAILS, FLAKY]);
    expect(REPEATS).toBe(5);
  });

  test('are skipped and named where the tree does not have them, the other suites’ without a word', () => {
    const gone = [
      'tests/shell/greens.spec.ts › Asking › passes too',
      'tests/shell/gone.spec.ts › passes',
      'tests/shell/greens.spec.ts › pass',
    ];

    const nested = rerun([gone[0], PASSES, PYTESTS, gone[1], UNIT_TESTS, gone[2]]);

    expect(nested.status, nested.output).toBe(0);
    expect(nested.executed).toEqual({ [PASSES]: Array(REPEATS).fill('passed') });
    expect(tree.listed()).toEqual([]);
    expect(nested.output).toContain(
      gone.map(name => `  SKIPPED ${name} - not in this tree\n`).join('') +
        "  🔂 1 of Playwright's 4 listed tests ran, 5 times each and never retried."
    );
    expect(nested.output).not.toContain('test_items.py');
    expect(nested.output).not.toContain('links.test.ts');
  });

  test('are not said to be gone where a spec does not load', () => {
    tree.write('tests/shell/broken.spec.ts', "import './no-such-module';\n");

    const nested = rerun([PASSES]);

    expect(nested.status, nested.output).toBe(1);
    expect(nested.output).toContain('no-such-module');
    expect(nested.output).not.toContain('SKIPPED');
    expect(nested.output).not.toContain('listed tests ran');
    expect(existsSync(tree.failedTests)).toBe(false);
  });

  for (const { left, name } of [
    { left: 'one the tree does not have', name: 'tests/shell/gone.spec.ts › passes' },
    { left: 'one of the backend’s suite', name: PYTESTS },
    { left: 'one of the unit suite', name: UNIT_TESTS },
  ]) {
    test(`pass with nothing to execute: ${left}`, () => {
      const nested = rerun([name]);

      expect(nested.status, nested.output).toBe(0);
      expect(nested.executed).toEqual({});
      expect(tree.listed()).toEqual([]);
    });
  }

  test('are this suite’s own by its config, which lists the reds and takes a list', () => {
    const { file, titlePath } = test.info();
    const name = [relative(FRONTEND, file), ...titlePath.slice(1)].join(' › ');
    const list = tree.writeLines('rerun-tests.txt', [name, 'tests/shell/gone.spec.ts › passes']);

    // Names the tests the run would execute, and executes none.
    const nested = playwright(FRONTEND, ['--list', '--pass-with-no-tests'], {
      DEV_RERUN_TESTS: list,
      DEV_FAILED_TESTS: tree.failedTests,
      ...tree.reportInTree,
    });

    expect(nested.status, nested.output).toBe(0);
    expect(nested.output).toContain(`Total: ${REPEATS} tests in 1 file`);
    expect(nested.output).toContain("🔂 1 of Playwright's 2 listed tests ran");
    expect(tree.listed()).toEqual([]);
  });

  test('run again outside the detect-flakes mode', () => {
    process.env.DEV_RERUN_TESTS = tree.failedTests;
    try {
      expect(detectFlakes()).toEqual({ retries: 0, failOnFlakyTests: false, reporters: [] });
    } finally {
      delete process.env.DEV_RERUN_TESTS;
    }
  });
});
