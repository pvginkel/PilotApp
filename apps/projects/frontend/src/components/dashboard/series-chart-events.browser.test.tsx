/**
 * The events under a series on a line as they are drawn (series-chart.tsx; F164.6): the strip under the
 * axis, a cell on each day that holds an event of a kind drawn, an error's in a colour of its own, which
 * follows a drag under way; the pointer's panel, which counts a day's by kind; and what stands there, and
 * in Options, where the scope holds none, where the axis is no line and where they failed. The strip's
 * geometry is series-events.test.ts's, and the switches of its kinds event-options.browser.test.tsx's.
 */

import { describe, expect, test, vi } from 'vitest';
import { page, userEvent, type Locator } from 'vitest/browser';
import type { ViewState } from '@/lib/dashboard/state';
import { boxOf, textsOf } from 'pilot-ui/testing/boxes';
import { drag, letGo, placeOn, pointAt, tipHeads, tipLines } from '@/testing/chart-pointer';
import { HeadedView } from '@/testing/dash';
import { day, point, seriesAt, strip, version } from '@/testing/dashboard-series';
import { mount } from '@/testing/mount';

/** The first twenty days of November, the 1st at the first place, and a later version on the 13th. */
const DAYS = Array.from({ length: 20 }, (_, at) => day(at + 1, []));
const FROM = 't=all&by=project&p=time,day&m=cost.sum&col=none';
const onDays = (state: ViewState) => seriesAt(state, DAYS, { 'cost.sum': DAYS.map(() => 1) }, { markers: [version('2026-11-13T10:00:00Z', '1.1')] });

/** The places of the days with an error, and of the one day with something stirred, which has none. */
const ERRORS = [3, 7, 9, 12, 19];
const STIRRED = 4;

/** Six errors on five of the days, and what was no error on three. */
const HELD = strip([
  [DAYS[3].key, [1, 0, 0, 0]],
  [DAYS[STIRRED].key, [0, 0, 1, 0]],
  [DAYS[7].key, [0, 1, 0, 1]],
  [DAYS[9].key, [0, 1, 0, 0]],
  [DAYS[12].key, [1, 1, 0, 2]],
  [DAYS[19].key, [1, 0, 0, 0]],
]);

type Screen = Awaited<ReturnType<typeof mount>>;

/** The strip and what is around it, by its parts, and Options. */
function partsOf(screen: Screen) {
  const events = screen.getByTestId('dashboard.series.events');
  const panel = screen.getByTestId('dashboard.options.panel');
  return {
    plot: screen.getByTestId('dashboard.series'),
    surface: screen.getByTestId('dashboard.series.surface'),
    events,
    others: events.css('path.evcell:not(.err)'),
    errors: events.css('path.evcell.err'),
    none: screen.getByTestId('dashboard.series.events.none'),
    failed: screen.getByTestId('dashboard.series.events-failed'),
    options: screen.getByTestId('dashboard.options'),
    panel,
    group: (name: string) => panel.getByRole('group', { name, exact: true }),
  };
}

/** The places on an axis of `count` points of the cells of `path`, none where there is no such path. */
function placesOf(path: Locator, count: number): number[] {
  const { width } = boxOf(page.getByTestId('dashboard.series.surface'));
  const d = path.query()?.getAttribute('d') ?? '';
  return Array.from(d.matchAll(/M([\d.]+),[\d.]+h([\d.]+)/g), ([, x, wide]) => Math.floor(((Number(x) + Number(wide) / 2 - 74) / width) * count));
}

describe('The strip under a series', () => {
  test('marks the days that hold an error, and once others are chosen theirs beside them in another colour; the pointer counts a day’s by kind, the errors first', async () => {
    const screen = await mount(<HeadedView cardHead from={FROM} answer={onDays} events={HELD} drills={{ rows: undefined, series: { point: vi.fn(), item: vi.fn() } }} />);
    const { surface, events, others, errors, none, options } = partsOf(screen);

    await expect.element(events).toHaveLength(1);
    expect(placesOf(errors, 20)).toEqual(ERRORS);
    expect(others.query()).toBeNull();
    expect(none.query()).toBeNull();

    // On the strip itself, over the 13th: two errors, and two that are none beside them.
    const [plot, cells] = [boxOf(surface), boxOf(errors)];
    expect(cells.top).toBeGreaterThan(plot.top);
    expect(cells.bottom).toBeLessThan(plot.bottom);
    await pointAt(placeOn(12.5, 20, cells.top + cells.height / 2 - plot.top));
    await expect.element(screen.getByTestId('dashboard.cross').css('line')).toHaveLength(1);
    expect(tipHeads()).toEqual([expect.stringMatching(/^Fri /), '4 events', 'A marker']);
    expect(tipLines()).toEqual([
      expect.stringMatching(/^Cost: /),
      'It burnt: 1',
      'It spilt: 1',
      '(It tasted: 2)',
      'A click sets the time to it',
      expect.stringMatching(/^Oven version 1\.1, /),
    ]);

    await options.click();
    await screen.getByTestId('dashboard.options.event.stirred').click();

    await expect.element(others).toHaveLength(1);
    expect(placesOf(others, 20)).toEqual([STIRRED]);
    expect(placesOf(errors, 20)).toEqual(ERRORS);
    const colours = [errors, others].map((path) => getComputedStyle(path.element()).fill);
    expect(new Set(colours).size).toBe(2);
  });

  test('stands under no weekday’s axis, which has no events and no markers, nor their switches in Options', async () => {
    const weekdays = (state: ViewState) => seriesAt(state, [1, 2, 3, 4, 5].map((of) => point(of, [])), { 'cost.sum': [1, 1, 1, 1, 1] });
    const screen = await mount(<HeadedView cardHead from="t=all&by=project&p=time,weekday&m=cost.sum&col=none" answer={weekdays} />);
    const { events, options, panel, group } = partsOf(screen);
    await expect.element(screen.getByTestId('dashboard.series.panel')).toHaveLength(1);

    await options.click();

    await expect.element(panel).toBeVisible();
    expect(events.query()).toBeNull();
    for (const heading of ['Markers', 'Events', 'Error events', 'Other events']) expect(group(heading).query(), heading).toBeNull();
  });

  test('says that the scope holds no event, in its track’s place, as Options does', async () => {
    const quiet = (state: ViewState) => seriesAt(state, [DAYS[0]], { 'cost.sum': [1] });
    const screen = await mount(<HeadedView cardHead from={FROM} answer={quiet} events={strip([], { kinds: [] })} />);
    const { events, none, options, group } = partsOf(screen);

    await expect.element(none).toHaveTextContent('No events in this scope');
    await expect.element(screen.getByTestId('dashboard.series.name')).toHaveLength(1);
    expect(events.css('.evtrack').query()).toBeNull();
    await options.click();
    for (const heading of ['Error events', 'Other events']) await expect.element(group(heading)).toHaveTextContent(`${heading}None in this scope`);
  });

  test('that failed is left out, the chart lower by its room and no longer busy: a line under it says so, and Options', async () => {
    const screen = await mount(<HeadedView cardHead from={FROM} answer={onDays} events="failed" />);
    const { plot, events, errors, failed, options, panel, group } = partsOf(screen);
    const words = 'The events did not load: the chart is drawn without them';

    await expect.element(failed).toHaveTextContent(words);
    await expect.element(screen.getByTestId('dashboard.series.panel')).toHaveLength(1);
    expect(events.query()).toBeNull();
    await expect.element(plot).toHaveAttribute('aria-busy', 'false');
    const without = boxOf(plot).height;
    await options.click();
    await expect.element(group('Events')).toHaveTextContent(`Events${words}`);
    await userEvent.keyboard('{Escape}');
    await expect.element(panel).not.toBeInTheDocument();

    await screen.rerender(<HeadedView cardHead from={FROM} answer={onDays} events={HELD} />);

    await expect.element(events).toHaveLength(1);
    expect(placesOf(errors, 20)).toEqual(ERRORS);
    expect(failed.query()).toBeNull();
    expect(boxOf(plot).height).toBe(without + 14);
  });

  test('is of the days in view, and follows a drag under way; Options counts theirs', async () => {
    const onState = vi.fn<(state: string, replace: boolean) => void>();
    const screen = await mount(<HeadedView cardHead from={FROM} answer={onDays} events={HELD} onState={onState} />);
    const { errors, options } = partsOf(screen);
    await screen.getByTestId('dashboard.window.in').click();
    // From the 6th to the 15th.
    await expect.element(screen.getByTestId('dashboard.window.words')).toMatchTextContent(/ · 10 of 20 days \(zoomed\)$/);
    await expect.poll(() => placesOf(errors, 10)).toEqual([2, 4, 7]);

    await drag([placeOn(8.5, 10), placeOn(6.5, 10)], 'Right');

    // Two days on, the button held still.
    await expect.poll(() => placesOf(errors, 10)).toEqual([0, 2, 5]);
    expect(onState).toHaveBeenCalledTimes(1);
    await letGo('Right');
    expect(onState.mock.lastCall).toEqual([expect.stringMatching(/&z=/), true]);
    await options.click();
    // One burnt and three spilt of the six, and what was tasted beside two of them.
    expect(textsOf(screen.getByTestId('dashboard.options.panel').getByTestId(/^dashboard\.options\.event\.\w+\.count$/))).toEqual(['1', '3', '0', '3']);
  });
});
