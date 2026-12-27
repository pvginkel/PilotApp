/**
 * The lint rule that every Playwright test has one tag that names its reason to be one
 * (eslint.app.reason-tag.js): what is a test to it, which tags it takes, and in which files. Called
 * with invented specs, by ESLint's own Linter on the frontend's whole config, so that what is pinned
 * is the rule as it is turned on.
 */

import { join } from 'node:path';
import { Linter } from 'eslint';
import { describe, expect, test } from 'vitest';
import config from '../../eslint.config.js';
import { FRONTEND } from './nested-runs';

const SPEC = 'tests/shell/ask.spec.ts';

const linter = new Linter({ cwd: FRONTEND });

/** What the rule says of a source, as its file would be linted. */
const said = (source: string, file: string = SPEC) =>
  linter
    .verify(source, config as Linter.Config[], join(FRONTEND, file))
    // A source that does not parse is no rule's to refuse, and would pass for one that is let be.
    .filter(({ ruleId }) => ruleId === null || ruleId === 'app/reason-tag');

const refusals = (source: string, file?: string) => said(source, file).map(({ messageId, message }) => messageId ?? message);

const tagged = (tag: string) => `test('opens', { tag: ${tag} }, async ({ page }) => {});`;

describe('The reason of a Playwright test', () => {
  for (const [what, source] of Object.entries({
    'a test': "test('opens', async ({ page }) => {});",
    'one of the core': tagged("'@core'"),
    'one with details of another kind': "test('opens', { annotation: { type: 'issue' } }, async () => {});",
    'one whose describe has a tag': "test.describe('Asking', { tag: '@wire' }, () => { test('opens', async () => {}); });",
    'each of a loop': 'for (const at of [1, 2]) { test(`opens ${at}`, async () => {}); }',
    'a skipped one': "test.skip('opens', async () => {});",
    'a skipped one of no tag but the core': "test.skip('opens', { tag: '@core' }, async () => {});",
    'one alone': "test.only('opens', async () => {});",
    'one to be fixed, its title a variable': "const opens = 'opens'; test.fixme(opens, async () => {});",
    'one that fails, its body a function by name': "async function opens() {} test.fail('opens', opens);",
    'one whose body is a variable': "const opens = async () => {}; test.skip('opens', opens);",
    'one under another name': "import { test as it } from '../support/fixtures'; it('opens', async () => {});",
    'one with fixtures of its own': "const signedIn = test.extend<{ me: string }>({ me: 'ada' }); signedIn('opens', async () => {});",
    'one skipped on a condition': "(process.env.CI ? test : test.skip)('opens', async () => {});",
    'one that a helper declares': "const opens = (title: string, body: () => void) => test(title, body);",
    'one of a helper that is handed the test': "function opens(test: typeof base) { test('opens', async () => {}); }",
  })) {
    test(`is asked of ${what}`, () => {
      expect(refusals(source)).toEqual(['none']);
    });
  }

  test('is asked of a test that a helper beside the specs declares, and of no unit test there', () => {
    const source = "test('opens', () => {});";

    expect(refusals(source, 'tests/support/opens.ts')).toEqual(['none']);
    expect(refusals(source, 'tests/support/opens.test.ts')).toEqual([]);
  });

  for (const [what, source] of Object.entries({
    'a skip on a condition': "test('opens', { tag: '@wire' }, async () => { test.skip(!process.env.CI, 'why'); test.skip(); });",
    'one whose words are a variable': "const OFF = true; const WHY = 'why'; test.skip(OFF, WHY);",
    'one whose condition is a function': "test.skip(({ browserName }) => browserName !== 'chromium', 'why');",
    'a mark on the test that runs': 'test.fail(); test.fixme(); test.slow(); test.setTimeout(1_000);',
    'a describe, a step, a hook and a setting':
      "test.describe.only('Asking', () => { test.use({ locale: 'en' }); test.beforeEach(async () => { await test.step('opens', async () => {}); }); });",
    'an invented suite in a string': "const SPEC = `test('opens', () => {});`;",
    'a check that a helper calls its test': 'const first = (test: (at: number) => boolean) => [1, 2].find((at) => test(at));',
  })) {
    test(`is not asked of ${what}`, () => {
      expect(refusals(source)).toEqual([]);
    });
  }

  for (const reason of ['@wire', '@live', '@flow', '@auth', '@persist', '@platform', '@build', '@cache']) {
    test(`is ${reason}, alone or beside what else the test is`, () => {
      expect(refusals(tagged(`'${reason}'`))).toEqual([]);
      expect(refusals(tagged(`['@core', '${reason}']`))).toEqual([]);
      expect(refusals(tagged(`['${reason}', '@preview', '@slow']`))).toEqual([]);
    });
  }

  test('is @harness in the suite’s own specs alone', () => {
    const source = tagged("'@harness'");

    expect(refusals(source, 'tests/infrastructure/sse/stream.spec.ts')).toEqual([]);
    expect(refusals(source, 'tests/work/harness.spec.ts')).toEqual([]);
    expect(refusals(source)).toEqual(['harness']);
    expect(refusals(source, 'tests/work/pause.spec.ts')).toEqual(['harness']);
  });

  for (const { is, refusal, tags } of [
    { is: 'one, not two', refusal: 'several', tags: ["['@wire', '@live']", "['@core', '@wire', '@cache']"] },
    { is: 'no tag that nothing knows', refusal: 'unknown', tags: ["'@wires'", "'wire'", "['@core', '@wire', '@smoke']"] },
    { is: 'a literal on the test', refusal: 'unreadable', tags: ['REASON', "['@core', REASON]", "slow ? ['@slow', '@wire'] : '@wire'"] },
  ]) {
    test(`is ${is}`, () => {
      for (const tag of tags) expect(refusals(tagged(tag)), tag).toEqual([refusal]);
    });
  }

  test('is read in no details that stand elsewhere', () => {
    for (const details of ['DETAILS', "{ ...DETAILS, tag: '@wire' }", '{ tag }']) {
      expect(refusals(`test('opens', ${details}, async () => {});`), details).toEqual(['unreadable']);
    }
  });

  test('is named in what lint says, with every tag there is and what a test that none fits is', () => {
    const [{ message }] = said("test('opens', async () => {});");

    expect(message).toContain('@wire (a round trip to the server), @live (a live update), @flow (');
    expect(message).toContain("is a unit test (docs/unit-tests.md, and the root's docs/change-discipline.md)");
    expect(message).not.toContain('@harness');
    expect(said("test('opens', async () => {});", 'tests/work/harness.spec.ts')[0].message).toContain('@harness (');
    expect(said(tagged("['@core', '@wires']"))[0].message).toMatch(/^@wires is no tag of this suite's\. .*@cache \(.*@core, @preview, @slow/);
  });
});
