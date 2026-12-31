/**
 * The gold bar (F125, F135.7), of the conditions given to it: off a phone a badge each, in the order they come in, with
 * its words and since when, its whole line its title, or in the popover of one that has a button; on a phone a line each
 * with its words alone, a tap opening a flyout with the whole line. The bar's colours are gold-bar-look's, its places
 * gold-bar-place's and gold-bar-phone's, and a press on a button gold-bar-button's. That the conditions come and go as
 * Core has them is tests/shell/gold-bar.spec.ts's.
 */

import { textsOf } from 'pilot-ui/testing/boxes';
import { advance, setDate, stopClock } from 'pilot-ui/testing/clock';
import { beforeEach, describe, expect, test } from 'vitest';
import { page, userEvent } from 'vitest/browser';
import { render } from 'vitest-browser-react';
import { GoldBadges, GoldBar } from '@/components/shell/gold-bar';
import type { Condition } from '@/lib/conditions';
import { condition, FIVE_HOUR_HALT, OUTAGE, THAT_AFTERNOON, UPDATE, WEEK_HALT } from '@/testing/conditions';

const MINUTE = 60_000;

const none = () => Promise.reject(new Error('A button was pressed'));

/** The badges in the top bar, and what the popover that is open says. */
async function badges(...conditions: Condition[]) {
  const screen = await render(<GoldBadges conditions={conditions} onPress={none} />);
  return { badges: screen.getByTestId('shell.gold-badges.badge'), popover: screen.getByRole('dialog'), text: screen.getByTestId('shell.gold-line.text') };
}

/** The lines on a phone, and what the flyout that is open says. */
async function lines(...conditions: Condition[]) {
  await page.viewport(390, 844);
  const screen = await render(<GoldBar conditions={conditions} onPress={none} />);
  return {
    lines: screen.getByTestId('shell.gold-bar.line'),
    flyout: screen.getByRole('dialog'),
    text: screen.getByTestId('shell.gold-line.text'),
    now: (...now: Condition[]) => screen.rerender(<GoldBar conditions={now} onPress={none} />),
  };
}

const LINES = [
  { what: 'the controller unreachable', given: OUTAGE, icon: 'lucide-server-off', line: 'The controller has been unreachable since 12:00. Nothing starts until it answers.' },
  {
    what: 'Pilot updating its store',
    given: UPDATE,
    icon: 'lucide-refresh-cw',
    line: 'Pilot is updating its store since 12:00. No chat answers and no job of Pilot’s starts until it is done; work items go on.',
  },
  {
    what: 'the week’s halt',
    given: WEEK_HALT,
    icon: 'lucide-octagon-pause',
    line:
      'Work items have been halted at the week’s usage limit since 12:00. 92% of the week’s quota is used, as of 13:20. ' +
      'No work item starts until a reading puts it under the limit; chats and Pilot’s own jobs go on.',
  },
  {
    what: 'the five-hour halt',
    given: FIVE_HOUR_HALT,
    icon: 'lucide-hourglass',
    line:
      'Work items have been halted at the five-hour usage limit since 12:00. 80% of the five-hour window’s quota is used. ' +
      'Pilot has stopped every running work item, and none starts until a reading puts it under the limit; chats and Pilot’s own jobs go on.',
  },
  { what: 'one that no code names', given: condition(), icon: 'lucide-hourglass', line: 'The harbour has been in fog since 12:00. No ship sails.' },
];

const keysOf = (each: { elements: () => Element[] }) => each.elements().map((one) => one.getAttribute('data-condition'));

beforeEach(() => stopClock(THAT_AFTERNOON));

describe.each(LINES)('The gold bar shows $what', ({ given, icon, line }) => {
  test('off a phone, a badge with its words and since when, its line its title, or in the popover of one with a button', async () => {
    const { badges: badge, text } = await badges(given);
    await expect.element(badge).toHaveTextContent(`${given.words} since 12:00`);
    await expect.element(badge.css(`.${icon}`)).toBeVisible();
    if (given.button === null) {
      await expect.element(badge).toHaveAttribute('title', line);
      expect(badge.element().tagName).toBe('SPAN');
      return;
    }
    await expect.element(badge).not.toHaveAttribute('title');
    await badge.click();
    await expect.element(text).toHaveTextContent(line);
  });

  test('on a phone, a line with its words alone, its whole line and its button in the flyout that a tap opens', async () => {
    const { lines: strip, flyout, text } = await lines(given);
    await expect.element(strip).toHaveTextContent(given.words);
    await expect.element(strip.css(`.${icon}`)).toBeVisible();
    await strip.click();
    await expect.element(text).toHaveTextContent(line);
    expect(textsOf(flyout.getByRole('button'))).toEqual(given.button === null ? [] : [given.button.words]);
  });
});

test('all of them stand in the order in which they come, off a phone those with a button alone to press', async () => {
  const all = [WEEK_HALT, OUTAGE, FIVE_HOUR_HALT, UPDATE];
  const order = ['week_halt', 'outage', 'five_hour_halt', 'store_update'];
  const { badges: each } = await badges(...all);
  expect(keysOf(each)).toEqual(order);
  expect(keysOf(page.getByRole('button'))).toEqual(['week_halt']);
  const { lines: strips } = await lines(...all);
  expect(keysOf(strips)).toEqual(order);
});

test('two sources can have a condition of the same key, which are two', async () => {
  const { badges: each } = await badges(condition({ words: 'Fog in the harbour' }), condition({ words: 'Fog at sea' }));
  expect(textsOf(each)).toEqual(['Fog in the harbour since 12:00', 'Fog at sea since 12:00']);
});

test('nothing dismisses a badge, and a line goes with its condition, its open flyout with it', async () => {
  const { badges: badge } = await badges(OUTAGE);
  await badge.click();
  await userEvent.keyboard('{Escape}');
  await expect.element(badge).toBeVisible();

  const { lines: strips, flyout, text, now } = await lines(UPDATE, WEEK_HALT);
  await strips.nth(0).click();
  await expect.element(text).toMatchTextContent(/^Pilot is updating its store since/);
  await now(WEEK_HALT);
  await expect.element(flyout).not.toBeInTheDocument();
  expect(textsOf(strips)).toEqual(['Halted at the week’s limit']);
});

test('a time gets its date on a page that is left open past midnight, and has it on one that is opened on a later day', async () => {
  setDate('2026-10-20T21:58:00Z');
  const { badges: badge } = await badges(OUTAGE);
  const line = (since: string) => `The controller has been unreachable since ${since}. Nothing starts until it answers.`;
  await advance(MINUTE);
  await expect.element(badge).toHaveTextContent('Controller unreachable since 12:00');
  await expect.element(badge).toHaveAttribute('title', line('12:00'));
  await advance(2 * MINUTE);
  await expect.element(badge).toHaveTextContent('Controller unreachable since 20 Oct, 12:00');
  await expect.element(badge).toHaveAttribute('title', line('20 Oct, 12:00'));

  setDate('2026-10-22T06:00:00Z');
  const { lines: strip, text } = await lines(WEEK_HALT);
  await strip.click();
  await expect.element(text).toMatchTextContent(/ since 20 Oct, 12:00\. 92% of the week’s quota is used, as of 20 Oct, 13:20\. /);
});
