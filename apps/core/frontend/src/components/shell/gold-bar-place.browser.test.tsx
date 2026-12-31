/**
 * The gold bar's badges in the top bar (F125, F111): after the navigation, on the bar's middle; and where the bar is too
 * short for the navigation and every badge, each badge its icon alone ("Badges first", F175.1). What a badge says is
 * gold-bar.browser.test.tsx's.
 */

import { boxOf } from 'pilot-ui/testing/boxes';
import { stopClock } from 'pilot-ui/testing/clock';
import { hidePage, showPage } from 'pilot-ui/testing/hiding';
import { expect, test } from 'vitest';
import { page, userEvent } from 'vitest/browser';
import { render } from 'vitest-browser-react';
import { AvatarMenu } from '@/components/shell/avatar-menu';
import { TopBar } from '@/components/shell/bars';
import { BarEntries } from '@/components/shell/entries';
import { GoldBadges } from '@/components/shell/gold-bar';
import { WindowFrame } from '@/components/shell/window-frame';
import type { Entry } from '@/lib/apps';
import type { Condition } from '@/lib/conditions';
import { SIZE } from '@/lib/look';
import { FIVE_HOUR_HALT, OUTAGE, THAT_AFTERNOON, WEEK_HALT } from '@/testing/conditions';
import { person } from '@/testing/people';

const ENTRIES: Entry[] = ['Harbour', 'Ships', 'Charts'].map((title) => ({ title, address: `/${title}`, phone: true, icon: '<svg viewBox="0 0 24 24"></svg>' }));
const nothing = () => undefined;

/** The top bar under these conditions, with all that stands in it. */
async function bar(first: Condition[]) {
  stopClock(THAT_AFTERNOON);
  const under = (conditions: Condition[]) => (
    <WindowFrame>
      <div className="own-part">
        <TopBar
          entries={<BarEntries entries={ENTRIES} current={ENTRIES[0]} dots={[]} onGo={nothing} addressOf={({ address }) => address} />}
          badges={<GoldBadges conditions={conditions} onPress={() => Promise.reject(new Error('A button was pressed'))} />}
          menu={<AvatarMenu self={person()} onProfile={nothing} onSignOut={nothing} />}
        />
      </div>
    </WindowFrame>
  );
  const screen = await render(under(first));
  const own = screen.getByTestId('app-shell.topbar');
  const badges = screen.getByTestId('shell.gold-badges');
  const words = () => badges.getByTestId('shell.gold-badges.badge.words').elements().map((each) => each.getBoundingClientRect().width);
  return {
    redraw: (conditions: Condition[]) => screen.rerender(under(conditions)),
    own,
    entries: screen.getByTestId('shell.entries'),
    badges,
    badge: (key: string) => badges.css(`[data-testid="shell.gold-badges.badge"][data-condition="${key}"]`),
    popover: screen.getByTestId('shell.gold-badges.popover'),
    /** How wide each badge's words are drawn. */
    words,
    whole: () => words().every((width) => width > 100),
    /** The width that the bar needs with the words: the window's, less what its spacer takes. */
    need: () => innerWidth - boxOf(own.css('.spacer')).width,
  };
}

test('they stand after the navigation, on the middle of the bar', async () => {
  const { own, entries, badge } = await bar([OUTAGE]);
  const [top, navigation, first] = [own, entries, badge('outage')].map(boxOf);
  expect(first.x).toBeCloseTo(navigation.right + 16, 0);
  expect(first.y + first.height / 2).toBeCloseTo(top.y + top.height / 2, 0);
});

test.each([1, 4])('they are their icons alone where the bar is too short for all of it, and have their words again once it has room, at size %i of the UI', async (size) => {
  SIZE.keep(size);
  await page.viewport(1199, 800);
  const { own, entries, badge, popover, words, whole, need } = await bar([WEEK_HALT, FIVE_HOUR_HALT]);
  expect(words()).toHaveLength(2);
  expect(whole()).toBe(true);
  const [navigation, needed] = [boxOf(entries), need()];

  const short = Math.floor(needed) - 10;
  await page.viewport(short, 800);
  await expect.poll(() => words().every((width) => width < 2)).toBe(true);
  const [week, fiveHour] = [badge('week_halt'), badge('five_hour_halt')];
  for (const each of [week, fiveHour]) expect(boxOf(each).width).toBeLessThan(60);
  await expect.element(fiveHour).toHaveAttribute('title', expect.stringMatching(/^Work items have been halted at the five-hour usage limit since 12:00\. /));
  await expect.element(fiveHour).toHaveTextContent('Halted at the five-hour limit since 12:00');
  expect(boxOf(entries)).toEqual(navigation);
  expect(boxOf(own.css('.avatar')).right).toBeLessThanOrEqual(short - 19);
  await week.click();
  await expect.element(popover).toMatchTextContent(/^Work items have been halted at the week’s usage limit since 12:00\. /);
  await userEvent.keyboard('{Escape}');

  await page.viewport(Math.ceil(needed) + 10, 800);
  await expect.poll(whole).toBe(true);
});

test('they go by the room as conditions come and go, also in a page that is hidden and shown again', async () => {
  // One size, since the window gets as narrow as a phone's.
  SIZE.keep(1);
  await page.viewport(1199, 800);
  const { badges, words, whole, need, redraw } = await bar([WEEK_HALT]);
  // Room for the one badge's words, and not for two.
  await page.viewport(Math.ceil(need()) + 20, 800);
  await expect.poll(whole).toBe(true);
  await redraw([WEEK_HALT, FIVE_HOUR_HALT]);
  await expect.poll(words).toEqual([1, 1]);
  await redraw([WEEK_HALT]);
  await expect.poll(whole).toBe(true);

  await hidePage();
  await redraw([WEEK_HALT, FIVE_HOUR_HALT]);
  // Nothing is measured on a page without a size.
  await expect.element(badges).not.toHaveClass('icons');
  await showPage();
  await expect.poll(words).toEqual([1, 1]);
  await hidePage();
  await redraw([WEEK_HALT]);
  await showPage();
  await expect.poll(whole).toBe(true);
});
