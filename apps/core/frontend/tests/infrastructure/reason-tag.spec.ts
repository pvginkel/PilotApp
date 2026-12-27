/**
 * The lint rule that every Playwright test has one tag that names its reason to be one
 * (eslint.app.reason-tag.js): what is a test to it, which tags it takes, and in which files. Called
 * with invented specs, by ESLint's own Linter on the frontend's whole config, so that what is pinned
 * is the rule as it is turned on. No browser and no worker's services: the plain test of
 * @playwright/test.
 */

import { join, resolve } from 'node:path';
import { expect, test } from '@playwright/test';
import { Linter } from 'eslint';
import config from '../../eslint.config.js';

const FRONTEND = resolve(import.meta.dirname, '../..');
const SPEC = 'tests/ask.spec.ts';

const linter = new Linter({ cwd: FRONTEND });

/** What the rule says of a source, as its file would be linted. */
function said(source: string, file: string = SPEC) {
  return (
    linter
      .verify(source, config as Linter.Config[], join(FRONTEND, file))
      // A source that does not parse is no rule's to refuse, and would pass for one that is let be.
      .filter(({ ruleId }) => ruleId === null || ruleId === 'app/reason-tag')
      .map(({ messageId, message }) => messageId ?? message)
  );
}

const tagged = (tag: string) => `test('opens', { tag: ${tag} }, async ({ page }) => {});`;

test.describe('The reason of a Playwright test', () => {
  test('is asked of every test, however it is declared', { tag: '@harness' }, () => {
    for (const source of [
      "test('opens', async ({ page }) => {});",
      tagged("'@core'"),
      "test.describe('Asking', { tag: '@wire' }, () => { test('opens', async () => {}); });",
      'for (const at of [1, 2]) { test(`opens ${at}`, async () => {}); }',
      "test.skip('opens', async () => {});",
      "test.only('opens', async () => {});",
      "import { test as it } from './support/fixtures'; it('opens', async () => {});",
      "const signedIn = test.extend<{ me: string }>({ me: 'ada' }); signedIn('opens', async () => {});",
      'const opens = (title: string, body: () => void) => test(title, body);',
    ]) {
      expect(said(source), source).toEqual(['none']);
    }
    expect(said("test('opens', () => {});", 'tests/support/opens.ts')).toEqual(['none']);
  });

  test('is not asked of what is no test', { tag: '@harness' }, () => {
    for (const source of [
      "test('opens', { tag: '@wire' }, async () => { test.skip(!process.env.CI, 'why'); test.skip(); });",
      'test.fail(); test.fixme(); test.slow(); test.setTimeout(1_000);',
      "test.describe('Asking', () => { test.beforeEach(async () => { await test.step('opens', async () => {}); }); });",
      'const first = (test: (at: number) => boolean) => [1, 2].find((at) => test(at));',
    ]) {
      expect(said(source), source).toEqual([]);
    }
  });

  test('is one of eight, alone or beside what else the test is', { tag: '@harness' }, () => {
    for (const reason of ['@wire', '@live', '@flow', '@auth', '@persist', '@platform', '@build', '@cache']) {
      expect(said(tagged(`'${reason}'`)), reason).toEqual([]);
      expect(said(tagged(`['@core', '${reason}', '@preview', '@slow']`)), reason).toEqual([]);
    }
  });

  test('is one, known, and a literal on the test', { tag: '@harness' }, () => {
    expect(said(tagged("['@wire', '@live']"))).toEqual(['several']);
    expect(said(tagged("'@wires'"))).toEqual(['unknown']);
    expect(said(tagged('REASON'))).toEqual(['unreadable']);
    expect(said("test('opens', DETAILS, async () => {});")).toEqual(['unreadable']);
  });

  test('is @harness in the suite’s own specs alone', { tag: '@harness' }, () => {
    expect(said(tagged("'@harness'"), 'tests/infrastructure/toast/toast.spec.ts')).toEqual([]);
    expect(said(tagged("'@harness'"))).toEqual(['harness']);
  });
});
