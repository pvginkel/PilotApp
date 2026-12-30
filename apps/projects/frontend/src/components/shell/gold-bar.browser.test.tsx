/**
 * The gold bar (F125, F135.7), of the conditions given to it: off a phone a badge each, in the order
 * they come in, with its words and the time it began, its whole line its title; on a phone a line
 * each with the badge's words alone, a tap opening a flyout with the whole line, which goes with its
 * condition; the time dated once it is an earlier day than the viewer's today (R9). The bar's colours
 * are gold-bar-look.browser.test.tsx's, its places top-bar-badges.browser.test.tsx's and
 * gold-bar-phone.browser.test.tsx's, and the overrule a week's halt offers
 * week-overrule.browser.test.tsx's; the conditions coming and going, and what the overrule makes, are
 * tests/shell/gold-bar.spec.ts's, tests/work/usage-halts.spec.ts's and
 * tests/shell/quota-overrule.spec.ts's.
 */

import { beforeEach, describe, expect, test } from 'vitest';
import { page } from 'vitest/browser';
import { GoldBadges, GoldBar } from '@/components/shell/gold-bar';
import type { Condition } from '@/hooks/use-conditions';
import { textsOf } from 'pilot-ui/testing/boxes';
import { advance, setDate, stopClock } from 'pilot-ui/testing/clock';
import { mount } from '@/testing/mount';

const MINUTE = 60_000;

/** A condition that began at noon in Amsterdam on 20 October 2026, no halt unless its fields make it one. */
const condition = (over: Partial<Condition>): Condition => ({
  code: 'outage',
  since: '2026-10-20T10:00:00Z',
  setting: null,
  share: null,
  stale: null,
  taken_at: null,
  offer: null,
  target: null,
  ...over,
});
const OUTAGE = condition({ code: 'outage' });
const UPDATE = condition({ code: 'store_update' });
const WEEK = condition({ code: 'week_halt', setting: 'cooperative_stop', share: 0.92, stale: false, taken_at: '2026-10-20T10:00:00Z', offer: 'allowance', target: 0.97 });
const FIVE_HOURS = condition({ code: 'five_hour_halt', setting: 'hard_stop', share: 0.8, stale: false, taken_at: '2026-10-20T10:00:00Z' });

/** No test here makes the overrule a halt offers. */
const none = () => Promise.reject(new Error('An overrule was made'));

/** The badges the top bar draws. */
async function badges(...conditions: Condition[]) {
  const screen = await mount(<GoldBadges conditions={conditions} onOverrule={none} />);
  return screen.getByTestId('shell.gold-badges.badge');
}

/** The lines on a phone, and what the flyout open says. */
async function lines(...conditions: Condition[]) {
  await page.viewport(390, 844);
  const screen = await mount(<GoldBar conditions={conditions} onOverrule={none} />);
  return {
    lines: screen.getByTestId('shell.gold-bar.line'),
    line: (words: string) => screen.getByRole('button', { name: words }),
    flyout: screen.getByRole('dialog'),
    text: screen.getByTestId('shell.gold-line.text'),
    now: (...now: Condition[]) => screen.rerender(<GoldBar conditions={now} onOverrule={none} />),
  };
}

const UPDATING = 'Pilot is updating its store since 12:00. No chat answers and no job of Pilot’s starts until it is done; work items go on.';
const HALTED =
  'Work items have been halted at the five-hour usage limit since 12:00. 80% of the five-hour window’s quota is used. ' +
  'Pilot has stopped every running work item, and none starts until a reading puts it under the limit; chats and Pilot’s own jobs go on.';

describe('The gold bar', () => {
  beforeEach(() => {
    // The afternoon of the day the conditions began.
    stopClock('2026-10-20T14:00:00Z');
  });

  for (const { what, given, badge, title } of [
    { what: 'Pilot updating its store', given: UPDATE, badge: 'Pilot is updating since 12:00', title: UPDATING },
    { what: 'the five-hour halt', given: FIVE_HOURS, badge: 'Halted at the five-hour limit since 12:00', title: HALTED },
  ]) {
    test(`shows ${what}, a badge off a phone, its whole line its title and nothing to press`, async () => {
      const all = await badges(given);
      expect(textsOf(all)).toEqual([badge]);
      await expect.element(all).toHaveAttribute('title', title);
      await expect.element(page.getByRole('button')).not.toBeInTheDocument();
    });

    test(`shows ${what}, a line on a phone, its whole line and nothing to press in the flyout a tap opens`, async () => {
      const words = badge.replace(' since 12:00', '');
      const { lines: all, line, flyout, text } = await lines(given);
      expect(textsOf(all)).toEqual([words]);
      await line(words).click();
      await expect.element(text).toHaveTextContent(title);
      await expect.element(flyout.getByRole('button')).not.toBeInTheDocument();
    });
  }

  test('stands in the order the conditions come in, the store’s update before a halt', async () => {
    const all = await badges(UPDATE, WEEK);
    expect(all.elements().map((badge) => badge.getAttribute('data-condition'))).toEqual(['store_update', 'week_halt']);
  });

  test('drops a condition that ended, its open flyout with it', async () => {
    const { lines: all, line, flyout, text, now } = await lines(UPDATE, WEEK);
    await line('Pilot is updating').click();
    await expect.element(text).toHaveTextContent(UPDATING);
    await now(WEEK);
    await expect.element(flyout).not.toBeInTheDocument();
    expect(textsOf(all)).toEqual(['Halted at the week’s limit']);
  });

  describe('gives the date with the time a condition began once that is an earlier day,', () => {
    const line = (since: string) => `The controller has been unreachable since ${since}. Nothing starts until it answers.`;
    const own = (badge: Element) => ({ text: badge.textContent, title: badge.getAttribute('title') });
    const dated = { text: 'Controller unreachable since 20 Oct, 12:00', title: line('20 Oct, 12:00') };

    test('on the badge and in its title, on a page left open past its midnight', async () => {
      setDate('2026-10-20T21:58:00Z');
      const badge = (await badges(OUTAGE)).element();
      await advance(MINUTE);
      expect(own(badge)).toEqual({ text: 'Controller unreachable since 12:00', title: line('12:00') });
      await advance(2 * MINUTE);
      expect(own(badge)).toEqual(dated);
    });

    test('on the badge and in its title, on a page opened on a later day', async () => {
      setDate('2026-10-22T06:00:00Z');
      expect(own((await badges(OUTAGE)).element())).toEqual(dated);
    });

    test('in a phone’s flyout', async () => {
      setDate('2026-10-22T06:00:00Z');
      const { line: strip, text } = await lines(OUTAGE);
      await strip('Controller unreachable').click();
      await expect.element(text).toHaveTextContent(line('20 Oct, 12:00'));
    });
  });
});
