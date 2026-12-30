/**
 * The view's time (time-picker.tsx; F162.1, F162.2) on the catalogue's time it is given: collapsed,
 * its words, and its title from the answer's window; and its form, the ranges and the quota weeks,
 * From and To as they are typed, two days picked on the calendar, and the time at hand in the middle
 * of its list. The words and the bounds themselves are describe.test.ts's and time.test.ts's. That a
 * time set is a new entry, which lets the drawer's row go and reads the view again, is
 * tests/dashboard/time.spec.ts's.
 */

import { beforeEach, describe, expect, test, vi } from 'vitest';
import { userEvent } from 'vitest/browser';
import { TimeForm, TimePicker } from '@/components/dashboard/time-picker';
import type { Rows } from '@/lib/dashboard/rows-layout';
import { readState } from '@/lib/dashboard/state';
import { boxOf, textsOf } from 'pilot-ui/testing/boxes';
import { stopClock } from 'pilot-ui/testing/clock';
import { hidePage, showPage } from 'pilot-ui/testing/hiding';
import { InDash } from '@/testing/dash';
import { TIME, WORDS } from '@/testing/dashboard';
import { mount } from '@/testing/mount';

const words = { ...WORDS, time: TIME };
const at = (time: string) => readState(`t=${time}&by=project&m=cost.sum&col=none`);
/** The last seven days' window at the moment the tests stand at, today's end its own. */
const LAST_7_DAYS: Rows['window'] = [{ start: '2026-11-18T23:00:00Z', end: '2026-11-25T23:00:00Z' }];

beforeEach(() => {
  // A Wednesday, half past three in Amsterdam.
  stopClock('2026-11-25T14:30:00Z');
});

test.each([
  { time: 'all', window: null, reads: 'All time', title: 'All time' },
  { time: 'd7', window: LAST_7_DAYS, reads: 'Last 7 days', title: 'Thu 19 Nov 2026 00:00 – now, Europe/Amsterdam' },
  { time: 'qw', reads: 'Quota week 47' },
  { time: 'c,2026-01-07,2026-01-13', reads: '7 Jan – 13 Jan' },
])('the time reads collapsed “$reads”, its title the time the view reads exactly', async ({ time, window, reads, title }) => {
  const screen = await mount(
    <InDash>
      <TimePicker state={at(time)} window={window} words={words} onTime={vi.fn()} />
    </InDash>,
  );
  await expect.element(screen.getByTestId('dashboard.time.words')).toHaveTextContent(reads);
  if (title !== undefined) await expect.element(screen.getByTestId('dashboard.time')).toHaveAttribute('title', title);
});

/** The form on the time `time`, by its parts; `reopened()` is the form opened again, on another. */
async function formOf(time: string, window: Rows['window'] = null) {
  const onTime = vi.fn();
  const drawn = (now: string) => (
    <InDash>
      <TimeForm key={now} state={at(now)} window={window} words={words} onTime={onTime} time={TIME} />
    </InDash>
  );
  const screen = await mount(drawn(time));
  const part = (name: string) => screen.getByTestId(`dashboard.time-picker.${name}`);
  const day = (n: number) => part('day').filter({ hasText: new RegExp(`^${n}$`) });
  return { part, day, from: part('from'), to: part('to'), apply: part('apply'), onTime, reopened: (now: string) => screen.rerender(drawn(now)) };
}

describe('The time’s form', () => {
  test('lists the catalogue’s ranges, then its quota weeks newest first, the one the view is on pressed, the zone and when the running week started at its foot; on all time its fields are empty, and Apply has nothing to apply', async () => {
    const { part, from, to, apply, reopened } = await formOf('all');
    const [ranges, weeks] = [part('range'), part('week')];
    const pressed = () => [...ranges.elements(), ...weeks.elements()].filter((each) => each.getAttribute('aria-pressed') === 'true').map((each) => each.textContent);
    expect(textsOf(ranges)).toEqual(['Today', 'Last 2 days', 'Last 7 days', 'This quota week', 'All time']);
    expect(textsOf(weeks)).toEqual(['Week 4719 Nov', 'Week 4612 Nov', 'Week 455 Nov', 'Week of 1 Nov1 Nov']);
    expect(pressed()).toEqual(['All time']);
    await expect.element(part('foot')).toMatchTextContent('Times in Europe/Amsterdam');
    await expect.element(part('foot')).toMatchTextContent('This quota week started Thu 19 Nov 11:00');
    await expect.element(from).toHaveValue('');
    await expect.element(to).toHaveValue('');
    await expect.element(apply).toBeDisabled();

    await reopened('wk,2026-11-19T10%3A00%3A00Z');
    expect(pressed()).toEqual(['Week 4719 Nov']);
  });

  test('takes From and To typed day first or ISO, a time of day optional, an empty one an open bound, and refuses neither and a range that ends before it starts', async () => {
    const { from, to, apply, onTime, reopened } = await formOf('all');
    await from.fill('22/11/2026');
    await expect.element(apply).toBeEnabled();
    await apply.click();
    expect(onTime.mock.calls).toEqual([[{ kind: 'between', start: '2026-11-22', end: null }]]);

    // A range opens on its own bounds, each as a field shows it.
    await reopened('c,2026-11-22,');
    await expect.element(from).toHaveValue('22 Nov 2026');
    await expect.element(to).toHaveValue('');
    await from.fill('');
    await expect.element(apply).toBeDisabled();
    await to.fill('nonsense');
    await expect.element(to).toHaveAttribute('aria-invalid', 'true');
    await expect.element(apply).toBeDisabled();
    // A range that ends before it starts, the end's year this one where none is typed: Apply refuses it, and so does Enter.
    await from.fill('2026-11-25 08:30');
    for (const end of ['22 Nov', '22 Nov 2026']) {
      await to.fill(end);
      await expect.element(from).toHaveAttribute('aria-invalid', 'false');
      await expect.element(to).toHaveAttribute('aria-invalid', 'true');
      await expect.element(apply).toBeDisabled();
    }
    await userEvent.keyboard('{Enter}');
    expect(onTime).toHaveBeenCalledOnce();

    await from.fill('');
    await to.fill('2 Jan 2001 17:45');
    await expect.element(to).toHaveAttribute('aria-invalid', 'false');
    await userEvent.keyboard('{Enter}');
    expect(onTime.mock.lastCall).toEqual([{ kind: 'between', start: null, end: '2001-01-02T17:45' }]);
  });

  test('picks two days on the calendar, the earlier the start, each field keeping a time of day only where one was typed', async () => {
    const { part, day, from, to, apply, onTime } = await formOf('d7', LAST_7_DAYS);
    // A range of the catalogue's opens on its bounds to the minute, its end now: a pick drops their times.
    await expect.element(from).toHaveValue('19 Nov 2026 00:00');
    await expect.element(part('month')).toHaveTextContent('November 2026');
    await expect.element(part('after')).toBeDisabled();
    await expect.element(day(25)).toHaveClass('today');
    await expect.element(day(26)).toBeDisabled();
    await part('before').click();
    await expect.element(part('month')).toHaveTextContent('October 2026');
    await day(12).click();
    await day(10).click();
    await expect.element(from).toHaveValue('10 Oct 2026');
    await expect.element(to).toHaveValue('12 Oct 2026');
    for (const picked of [10, 12]) await expect.element(day(picked)).toHaveAttribute('aria-pressed', 'true');
    await expect.element(day(11)).toHaveClass('in');
    await expect.element(day(13)).not.toHaveClass('in');

    // A time of day typed in From is kept by a pick; To, with none typed, takes the day whole.
    await from.fill('1 Oct 2026 08:30');
    await day(9).click();
    await day(5).click();
    await expect.element(from).toHaveValue('5 Oct 2026 08:30');
    await expect.element(to).toHaveValue('9 Oct 2026');
    await apply.click();
    expect(onTime.mock.calls).toEqual([[{ kind: 'between', start: '2026-10-05T08:30', end: '2026-10-09' }]]);
  });
});

test('The time at hand stands in the middle of its list, also where the form comes in a page that is hidden, as that is shown', async () => {
  const starts = (week: number) => new Date(Date.UTC(2026, 10, 19 - 7 * week, 10)).toISOString().replace('.000', '');
  const weeks = Array.from({ length: 40 }, (_, week) => ({ starts_at: starts(week), ends_at: starts(week - 1), week: 47 - week, year: 2026, starts_on: null, running: week === 0 }));
  const time = { ...TIME, quota_weeks: weeks };
  const form = (
    <InDash>
      <TimeForm state={at(`wk,${encodeURIComponent(starts(20))}`)} window={null} words={{ ...words, time }} onTime={vi.fn()} time={time} />
    </InDash>
  );
  const screen = await mount(form);
  const list = screen.getByTestId('dashboard.time-picker.quick');
  const atHand = list.css('.on');
  const placed = () => ({ at: boxOf(atHand).top - boxOf(list).top, scrolled: list.element().scrollTop });
  await expect.element(atHand).toMatchTextContent('Week 27');
  const inSight = placed();
  expect(inSight.scrolled).toBeGreaterThan(100);
  expect(inSight.at).toBeCloseTo(boxOf(list).height / 2, -1);
  await screen.unmount();

  await hidePage();
  await mount(form);
  await showPage();
  expect(placed()).toEqual(inSight);
});
