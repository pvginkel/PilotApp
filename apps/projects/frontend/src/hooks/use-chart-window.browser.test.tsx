/**
 * The gestures that move a series' window (F164.5): a drag over the plot zooms to the points it takes
 * in, under a brush with a panel of its own, and nowhere where it comes back, goes up and down, or on
 * an axis that is no line; a right-button drag pans; Ctrl with the wheel zooms about the pointer and
 * Shift with it pans. Each draws the plot and the words of what is in view by hand (F164.1), nothing
 * of the card else changed, and writes its window once, as it ends; figures read again under a drag
 * are drawn as that ends. What a window holds and its words are series-window.test.ts's, the tools and
 * Undo window-tools.browser.test.tsx's, and that a gesture asks the server nothing
 * tests/dashboard/window.spec.ts's.
 */

import { describe, expect, onTestFinished, test, vi } from 'vitest';
import { cdp, page } from 'vitest/browser';
import type { Drills } from '@/hooks/use-drills';
import { figure } from '@/lib/dashboard/figures';
import type { Series } from '@/lib/dashboard/series-layout';
import type { ViewState } from '@/lib/dashboard/state';
import { boxOf, textsOf } from 'pilot-ui/testing/boxes';
import { changesOfCard, drag, dragOn, frames, letGo, placeOn, pointAt, tipHeads, tipLines } from '@/testing/chart-pointer';
import { advance, stopClock } from 'pilot-ui/testing/clock';
import { HeadedView } from '@/testing/dash';
import { colored, day, ordered, point, seriesAt } from '@/testing/dashboard-series';
import { mount } from '@/testing/mount';
import { pickSize } from '@/testing/size';

/** The first twenty days of November 2026, by the day: their cost by two sources, the dearest day the 15th, over the median cost of a turn. */
const DAYS = 20;
const SPLIT = Array.from({ length: DAYS }, (_, at) => [at === 14 ? 9 : 1 + at / 10, at % 3 === 0 ? 0 : 0.5]);
const COSTS = SPLIT.map(([chat, work]) => chat + work);
const POINTS = SPLIT.map((split, at) => day(at + 1, [], { split: [split, null] }));
const BY_DAY = 't=all&by=project&p=time,day&m=cost.sum&m=cost.median.pturn&col=source';
const byDay = (state: ViewState) => seriesAt(state, POINTS, { 'cost.sum': COSTS, 'cost.median.pturn': COSTS.map((cost) => cost / 4) }, { color: colored(0, 0) });

/** The window of the points from `first` to `last`, as an address writes it. */
const windowOf = (first: number, last: number) => `z=${Date.parse(POINTS[first].starts_at!) / 1000},${Date.parse(POINTS[last].ends_at!) / 1000}`;

/** Days by their places among the twenty, as words name them, the year with them once it is another. */
const named = (...days: number[]) => days.map((at) => `${['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'][at % 7]} ${at + 1} Nov( 2026)?`).join(' → ');
const inView = (first: number, last: number) => new RegExp(`^${named(first, last)} · ${last - first + 1} of 20 days \\(zoomed\\)$`);

/** What a gesture draws by hand. */
const BY_HAND = ['dashboard.series', 'dashboard.tip', 'dashboard.window.words'];

/** The view at `from` on `answer`, the window's tools over it, its moves and what a click on a point is told. */
async function viewAt(from: string, answer: (state: ViewState) => Series) {
  const onState = vi.fn<(state: string, replace: boolean) => void>();
  const drill = { point: vi.fn(), item: vi.fn() } satisfies Drills['series'];
  const drawn = (on: typeof answer) => <HeadedView cardHead from={from} answer={on} onState={onState} drills={{ rows: undefined, series: drill }} />;
  const screen = await mount(drawn(answer));
  await expect.element(screen.getByTestId('dashboard.series')).toBeVisible();
  return {
    screen,
    onState,
    /** The keys of the points a click drilled into. */
    drilled: () => drill.point.mock.calls.map(([into]) => into.key),
    surface: screen.getByTestId('dashboard.series.surface'),
    names: screen.getByTestId('dashboard.series.name'),
    words: screen.getByTestId('dashboard.window.words'),
    brush: screen.getByTestId('dashboard.brush'),
    tip: screen.getByTestId('dashboard.tip'),
    cross: screen.getByTestId('dashboard.cross').css('line'),
    /** The view drawn on another answer of its state, as the walk's event brings one. */
    again: (on: typeof answer) => screen.rerender(drawn(on)),
  };
}

describe('A drag over the plot', () => {
  test('zooms to the days under its brush, drawn by hand with its own panel in place of the crosshair until its release; the scale, the columns and the pointer are then on what is in view', async () => {
    const { screen, onState, surface, words, brush, tip, cross } = await viewAt(BY_DAY, byDay);
    await expect.element(words).toMatchTextContent(new RegExp(`^${named(0, 19)} · 20 days$`));
    const changes = changesOfCard(BY_HAND);
    const { left, width } = boxOf(surface);

    await drag([placeOn(4.4, DAYS), placeOn(9.6, DAYS)]);

    expect(boxOf(brush).left).toBeCloseTo(left + (4 * width) / DAYS, 0);
    expect(boxOf(brush).width).toBeCloseTo((6 * width) / DAYS, 0);
    expect(tipHeads()).toEqual([expect.stringMatching(new RegExp(`^Zoom into ${named(4, 9)}$`))]);
    expect(tipLines()).toEqual(['6 of the 20 days in view']);
    expect(cross.query()).toBeNull();
    expect(onState).not.toHaveBeenCalled();
    expect(changes()).toBe(0);

    await letGo();

    await expect.element(words).toMatchTextContent(inView(4, 9));
    expect(brush.query()).toBeNull();
    await expect.element(tip).not.toBeVisible();
    expect(onState.mock.calls).toEqual([[`${BY_DAY}&${windowOf(4, 9)}`, true]]);
    const cost = screen.getByTestId('dashboard.series.panel').first();
    expect(textsOf(cost.getByTestId('dashboard.series.scale')).at(-1)).toBe(figure('usd', COSTS[8]));
    // Of the six days, each has the first source's, and all but the 7th and the 10th the other's.
    expect(cost.css('path.column').elements().map((path) => path.getAttribute('d')!.split('M').length - 1)).toEqual([6, 4]);

    await pointAt(placeOn(1.5, 6));
    expect(tipLines()[0]).toContain(`Cost: ${figure('usd', COSTS[5])}`);
  });

  test('back where it began, or up and down, zooms nowhere and drills nowhere', async () => {
    const { onState, drilled, brush } = await viewAt(BY_DAY, byDay);
    const from = placeOn(4.5, DAYS);

    await drag([from, { x: from.x + 200, y: from.y }]);
    await expect.element(brush).toBeInTheDocument();
    await dragOn([{ x: from.x + 200, y: from.y }, { x: from.x + 2, y: from.y }]);
    expect(brush.query()).toBeNull();
    await letGo();
    await drag([{ x: from.x + 2, y: from.y }, { x: from.x + 2, y: from.y + 60 }]);
    await letGo();
    expect(drilled()).toEqual([]);

    // The click after them is the first that drills.
    await drag([from]);
    await letGo();
    await expect.poll(drilled).toEqual(['2026-11-05']);
    expect(onState).not.toHaveBeenCalled();
  });

  test('on a weekday’s axis, whose values come round again, does nothing: no brush, no window, no drill', async () => {
    const weekdays = [1, 2, 3, 4, 5].map((key) => point(key, [], { label: `Weekday ${key}` }));
    const { onState, drilled, brush } = await viewAt('t=all&by=project&p=time,weekday&m=cost.sum&col=none', (state) => seriesAt(state, weekdays, { 'cost.sum': [1, 2, 3, 4, 5] }));

    await drag([placeOn(0.5, 5), placeOn(2.5, 5)]);
    expect(brush.query()).toBeNull();
    await letGo();
    expect(drilled()).toEqual([]);

    await drag([placeOn(2.5, 5)]);
    await letGo();
    await expect.poll(drilled).toEqual([3]);
    expect(onState).not.toHaveBeenCalled();
  });

  for (const size of [0, 4]) {
    test(`has its brush under the pointer at the UI size ${Math.round(((29 + size) / 30) * 100)} %`, async () => {
      pickSize(size);
      const { onState, surface, brush, tip } = await viewAt(BY_DAY, byDay);
      const { left, width } = boxOf(surface);

      // At either end of a day's place, where a measure left zoomed reads the day beside it.
      const to = placeOn(17.94, DAYS);
      await drag([placeOn(14.06, DAYS), to]);

      expect(boxOf(brush).left).toBeCloseTo(left + (14 * width) / DAYS, 0);
      expect(boxOf(brush).right).toBeCloseTo(left + (18 * width) / DAYS, 0);
      expect(boxOf(tip).top - to.y).toBeCloseTo((14 * (29 + size)) / 30, 0);
      await letGo();
      await expect.poll(() => onState.mock.calls).toEqual([[`${BY_DAY}&${windowOf(14, 17)}`, true]]);
    });
  }

  test('under way is left alone by figures read again, its brush, its panel and the plot standing; the new figures are drawn as it ends', async () => {
    const turns = (count: number) => (state: ViewState) =>
      seriesAt(state, Array.from({ length: count }, (_, at) => ordered(`2026-11-12T${10 + at}:00:00Z`, [])), { 'calls.count': Array.from({ length: count }, () => 4) });
    const { screen, onState, words, brush, again } = await viewAt('t=all&by=pturn&p=order&m=calls.count&col=none', turns(4));
    await expect.element(words).toMatchTextContent(/ · 4 Pilot turns$/);
    const plot = screen.getByTestId('dashboard.series').element();
    const kept = () => plot.querySelectorAll('.kept').length;
    const [from, to] = [placeOn(1.5, 4), placeOn(2.5, 4)];
    await drag([from, to]);
    const held = [boxOf(brush), tipHeads(), tipLines()];
    plot.querySelectorAll('.dot, .column').forEach((mark) => mark.classList.add('kept'));
    const marks = kept();
    expect(marks).toBeGreaterThan(0);

    await again(turns(8));

    await expect.element(screen.getByTestId('dashboard.series.said')).toMatchTextContent('All 32');
    await frames();
    expect(kept()).toBe(marks);
    expect([boxOf(brush), tipHeads(), tipLines()]).toEqual(held);

    await dragOn([to, from]);
    await letGo();
    await expect.element(words).toMatchTextContent(/ · 8 Pilot turns$/);
    expect(kept()).toBe(0);
    expect(onState).not.toHaveBeenCalled();
  });
});

test('A right-button drag pans by hand, the plot and the words of what is in view following it; its window is written once, as it ends, no step for Undo; a right click alone does nothing', async () => {
  // The mouse stays the page's: its left button alone is let go before a test.
  onTestFinished(() => letGo('Right'));
  const zoomed = `${BY_DAY}&${windowOf(2, 5)}`;
  const { screen, onState, names, words, tip } = await viewAt(zoomed, byDay);
  await expect.element(words).toMatchTextContent(inView(2, 5));
  expect(names).toHaveLength(4);
  const first = names.first().element().textContent;
  const menus: boolean[] = [];
  const onMenu = (event: MouseEvent) => menus.push(event.defaultPrevented);
  window.addEventListener('contextmenu', onMenu);
  onTestFinished(() => window.removeEventListener('contextmenu', onMenu));
  const changes = changesOfCard(BY_HAND);

  await drag([placeOn(1.5, 4)], 'Right');
  await letGo('Right');
  expect(onState).not.toHaveBeenCalled();
  expect(changes()).toBe(0);

  const [from, to, past] = [0.25, 1.25, 3.75].map((at) => placeOn(at, 4));
  await drag([from, to], 'Right');
  // A day earlier, the first name one place on.
  await expect.element(names.nth(1)).toHaveTextContent(first!);
  await expect.element(words).toMatchTextContent(inView(1, 4));
  await expect.element(tip).not.toBeVisible();
  // Past the start of the axis it stops there, the drag still measured from where it began.
  await dragOn([to, past]);
  await expect.element(names.nth(2)).toHaveTextContent(first!);
  expect(onState).not.toHaveBeenCalled();
  expect(changes()).toBe(0);
  await dragOn([past, to]);
  await letGo('Right');

  await expect.poll(() => onState.mock.calls).toEqual([[`${BY_DAY}&${windowOf(1, 4)}`, true]]);
  await expect.element(words).toMatchTextContent(inView(1, 4));
  expect([menus.length > 0, menus.every(Boolean)]).toEqual([true, true]);
  expect(screen.getByTestId('dashboard.window.undo').query()).toBeNull();
});

test('The wheel with Ctrl zooms about the pointer and with Shift pans, each turn of it drawn at once and written once it rests; alone it scrolls the page', async () => {
  await page.viewport(1500, 700);
  stopClock();
  const { screen, onState, words, cross } = await viewAt(BY_DAY, byDay);
  const at = placeOn(5.5, DAYS);
  await pointAt(at);
  /** Turns the wheel where the mouse stands, `keys` held as the browser's protocol counts them: 2 is Ctrl, 8 Shift. */
  const wheel = (deltaY: number, keys = 0) => cdp().send('Input.dispatchMouseEvent', { type: 'mouseWheel', ...at, deltaX: 0, deltaY, modifiers: keys });
  const main = screen.getByTestId('dashboard.main').element();
  const [under] = tipHeads();
  expect(under).toMatch(new RegExp(`^${named(5)}$`));

  for (let notch = 0; notch < 3; notch += 1) await wheel(-100, 2);

  // Drawn before anything is written, the day under the pointer still under it, and the crosshair on it.
  await expect.element(words).toMatchTextContent(inView(4, 9));
  expect(tipHeads()[0]).toBe(under);
  expect(cross).toHaveLength(1);
  expect(onState).not.toHaveBeenCalled();
  await advance(400);
  expect(onState.mock.calls).toEqual([[`${BY_DAY}&${windowOf(4, 9)}`, true]]);

  await wheel(500, 8);
  await expect.element(words).toMatchTextContent(inView(6, 11));
  expect(onState).toHaveBeenCalledOnce();
  await advance(400);
  expect(onState.mock.calls.slice(1)).toEqual([[`${BY_DAY}&${windowOf(6, 11)}`, true]]);
  expect(main.scrollTop).toBe(0);

  await wheel(100);
  await expect.poll(() => main.scrollTop).toBeGreaterThan(0);
  await advance(400);
  expect(onState).toHaveBeenCalledTimes(2);
});
