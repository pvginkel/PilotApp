/**
 * The outage and both usage halts together on the gold bar (F125, F135.1, F135.7), in the order they
 * come in: off a phone a badge each, the week's halt's alone a button, which opens its line, the others
 * their line their title; on a phone a line each, a tap opening its whole line in a flyout, the week's
 * alone with the overrule it offers (F135.2). One condition by itself is gold-bar.browser.test.tsx's;
 * that the server says them, the outage first and the week's before the five-hour's, is
 * backend/tests/services/test_condition_service.py's, and that they come to the page
 * tests/shell/gold-bar.spec.ts's and tests/work/usage-halts.spec.ts's.
 */

import { beforeEach, expect, test } from 'vitest';
import { page, userEvent, type Locator } from 'vitest/browser';
import { GoldBadges, GoldBar } from '@/components/shell/gold-bar';
import type { Condition } from '@/hooks/use-conditions';
import { stopClock } from 'pilot-ui/testing/clock';
import { FIVE_HOUR_HALT, OUTAGE, THAT_AFTERNOON, weekHalt } from '@/testing/conditions';
import { mount } from '@/testing/mount';
import { ShellKeys } from '@/testing/shell-keys';

const CONDITIONS: Condition[] = [OUTAGE, weekHalt({ share: 0.9 }), { ...FIVE_HOUR_HALT, setting: 'hard_stop', share: 0.75 }];
const CODES = ['outage', 'week_halt', 'five_hour_halt'];

const OUTAGE_LINE = 'The controller has been unreachable since 12:00. Nothing starts until it answers.';
const WEEK_LINE =
  'Work items have been halted at the week’s usage limit since 12:00. 90% of the week’s quota is used. ' +
  'The running work items are asked to stop at their next step, and none starts until a reading puts it under the limit; chats and Pilot’s own jobs go on.';
const FIVE_HOUR_LINE =
  'Work items have been halted at the five-hour usage limit since 12:00. 75% of the five-hour window’s quota is used. ' +
  'Pilot has stopped every running work item, and none starts until a reading puts it under the limit; chats and Pilot’s own jobs go on.';

/** No test here makes the overrule a halt offers. */
const none = () => Promise.reject(new Error('An overrule was made'));

const codesOf = (each: Locator) => each.elements().map((one) => one.getAttribute('data-condition'));

beforeEach(() => stopClock(THAT_AFTERNOON));

test('the outage’s and both halts’ badges stand in their order, the week’s alone a button, opening its line; the others’ line is their title', async () => {
  const screen = await mount(<GoldBadges conditions={CONDITIONS} onOverrule={none} />);
  const badges = screen.getByTestId('shell.gold-badges.badge');
  expect(codesOf(badges)).toEqual(CODES);
  await expect.element(badges.nth(0)).toHaveAttribute('title', OUTAGE_LINE);
  await expect.element(badges.nth(2)).toHaveAttribute('title', FIVE_HOUR_LINE);
  expect(codesOf(screen.getByRole('button'))).toEqual(['week_halt']);

  await badges.nth(1).click();
  await expect.element(screen.getByRole('dialog').getByTestId('shell.gold-line.text')).toHaveTextContent(WEEK_LINE);
});

test('on a phone a line each in their order, a tap opening its whole line in a flyout, the week’s alone with its overrule', async () => {
  await page.viewport(390, 844);
  const screen = await mount(
    <>
      <ShellKeys />
      <GoldBar conditions={CONDITIONS} onOverrule={none} />
    </>,
  );
  const lines = screen.getByTestId('shell.gold-bar.line');
  const flyout = screen.getByRole('dialog');
  expect(codesOf(lines)).toEqual(CODES);
  expect(codesOf(screen.getByRole('button'))).toEqual(CODES);

  for (const { line, text, overrules } of [
    { line: 1, text: WEEK_LINE, overrules: 1 },
    { line: 2, text: FIVE_HOUR_LINE, overrules: 0 },
    { line: 0, text: OUTAGE_LINE, overrules: 0 },
  ]) {
    await lines.nth(line).click();
    await expect.element(flyout.getByTestId('shell.gold-line.text')).toHaveTextContent(text);
    expect(flyout.getByRole('button').elements()).toHaveLength(overrules);
    expect(flyout.getByTestId('shell.gold-line.overrule').elements()).toHaveLength(overrules);
    await userEvent.keyboard('{Escape}');
    await expect.element(flyout).not.toBeInTheDocument();
  }
});
