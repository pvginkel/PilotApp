/**
 * The detect-flakes mode (detect-flakes.ts): in a session's run, a failing test is rerun twice, a
 * test that passed only on a rerun is named flaky, apart from those that failed every attempt, and
 * keeps the run red, and past the cap a failing test is not rerun. Pinned on nested Playwright runs of
 * invented tests (nested-runs.ts), which take the mode's own settings, on a cap of 2.
 */

import { join } from 'node:path';
import { describe, expect, test, type TestContext } from 'vitest';
import RerunCapReporter, { detectFlakes, RERUN_CAP, RERUNS } from './detect-flakes';
import { InventedTree, PLAYWRIGHT_MODULE } from './nested-runs';

const MODULE = join(import.meta.dirname, 'detect-flakes.ts');

// In this order on the one worker: each failure's rerun is queued after the tests not yet run, so
// the third test's first attempt is the run's third failure, past the cap of 2.
const CASES = `
import { expect, test } from ${PLAYWRIGHT_MODULE};

test('passes on a rerun', ({}, testInfo) => {
  expect(testInfo.retry).toBeGreaterThan(0);
});

test('fails every attempt', () => {
  expect('every attempt').toBe('none');
});

test('fails past the cap', () => {
  expect('past the cap').toBe('none');
});
`;

describe('The detect-flakes mode', () => {
  const invented = (context: TestContext) => new InventedTree(context, { 'tests/cases.spec.ts': CASES }, { cap: 2 });

  test.concurrent('names a test that passed only on a rerun flaky, and keeps the run red', async (context) => {
    const nested = await invented(context).run(['--grep', 'passes on a rerun']);

    expect(nested.executed, nested.output).toEqual({ 'tests/cases.spec.ts › passes on a rerun': ['failed', 'passed'] });
    expect(nested.status, nested.output).toBe(1);
    expect(nested.output).toMatch(/\n {2}1 flaky\n.*passes on a rerun/);
    expect(nested.output).toContain(
      '🔁 The run is red: 1 test passed only on a rerun, named flaky above. A test named failed failed every attempt.',
    );
  });

  test.concurrent('reruns a failing test twice, and none past the cap, saying the cap was reached', async (context) => {
    const nested = await invented(context).run([]);

    expect(nested.executed, nested.output).toEqual({
      'tests/cases.spec.ts › passes on a rerun': ['failed', 'passed'],
      'tests/cases.spec.ts › fails every attempt': ['failed', 'failed', 'failed'],
      'tests/cases.spec.ts › fails past the cap': ['failed'],
    });
    expect(nested.status, nested.output).toBe(1);
    expect(nested.output).toMatch(/\n {2}2 failed\n.*fails every attempt.*\n.*fails past the cap.*\n {2}1 flaky\n/);
    expect(nested.output).toContain(
      '🔁 The cap of 2 failed tests a run was reached: past it, 1 test failed once and was not rerun:\n' +
        '    cases.spec.ts:12:1 › fails past the cap',
    );
  });

  test('is on in a session’s run alone, CI’s keeping the template’s settings', async () => {
    expect(detectFlakes(false)).toEqual({ retries: 0, failOnFlakyTests: false, reporters: [] });
    expect(detectFlakes(true)).toEqual({
      retries: RERUNS,
      failOnFlakyTests: true,
      reporters: [[MODULE, { cap: RERUN_CAP }]],
    });
    expect(RERUNS).toBe(2);
    // The operator, 2026-11-15: "Cap at 10".
    expect(RERUN_CAP).toBe(10);
    // Playwright loads a reporter by its module's path and takes its default export.
    const loaded = (await import(MODULE)) as { default: unknown };
    expect(loaded.default).toBe(RerunCapReporter);
  });
});
