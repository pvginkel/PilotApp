/**
 * The pointer over a chart (F164.3), drawn by hand (F164.1): over a series the crosshair stands at the
 * point under it across every panel and the events, the dot there grown, its panel by the pointer, left
 * of it where its right has no room; over the rows the crosshair stands at the same place on every
 * column's scale, and the panel says the bar's, the label's or the All row's. Nothing else of the card
 * changes, it stands where the pointer is at every size of the UI, and it reads the row the page
 * scrolls under a pointer that stands still. The panel's words are series-pointer.test.ts's and
 * rows-pointer.test.ts's, and that a move asks the server nothing tests/dashboard/pointer.spec.ts's.
 */

import { describe, expect, test, vi } from 'vitest';
import type { Locator } from 'vitest/browser';
import { figure } from '@/lib/dashboard/figures';
import type { Rows } from '@/lib/dashboard/rows-layout';
import { readState } from '@/lib/dashboard/state';
import { boxOf, textsOf } from 'pilot-ui/testing/boxes';
import { changesOfCard, drag, letGo, placeOn, pointAt, tipHeads, tipLines } from '@/testing/chart-pointer';
import { ViewOn } from '@/testing/dash';
import { answered, answerOf, row } from '@/testing/dashboard';
import { day, item, ordered, panel, ratio, series, strip } from '@/testing/dashboard-series';
import { mount } from '@/testing/mount';
import { pickSize } from '@/testing/size';

type Screen = Awaited<ReturnType<typeof mount>>;

/** What follows the pointer over a chart. */
const FOLLOWS = ['dashboard.tip', 'dashboard.cross'];

/** What follows the pointer on `screen`. */
const followed = (screen: Screen) => ({
  tip: screen.getByTestId('dashboard.tip'),
  cross: screen.getByTestId('dashboard.cross').css('line'),
  crossWords: screen.getByTestId('dashboard.cross.words'),
  hotDot: screen.getByTestId('dashboard.cross').css('.hotdot'),
});

/** The middle of a line, or of a dot, across the window. */
function middle(locator: Locator): number {
  const { left, width } = boxOf(locator);
  return left + width / 2;
}

/** How far the pointer's panel stands beside the pointer at `x`. */
function beside(tip: Locator, x: number): number {
  const { left, right } = boxOf(tip);
  return left > x ? left - x : x - right;
}

/** The place `across` and `down` a box, in parts of it, in whole pixels, as a mouse stands. */
function within(locator: Locator, across = 0.5, down = 0.5) {
  const { left, top, width, height } = boxOf(locator);
  return { x: Math.round(left + across * width), y: Math.round(top + down * height) };
}

/** Each step of the UI's size, 97 to 110 %. */
const zoomOf = (step: number) => (29 + step) / 30;

describe('Over a series', () => {
  test('the crosshair stands at the point under the pointer, its dot grown, the panel beside the pointer, at its left where its right has no room; all of it goes as the pointer leaves', async () => {
    const address = 't=all&by=project&p=time,day&m=r:per_call&m=cost.median.pturn&col=none&dw=dots:all';
    const last = 9;
    const shares = Array.from({ length: last + 1 }, (_, at) => 0.2 + at / 50);
    const dots = [item(2, 1.5), item(last, 0.75, { label: '#1 Tidy the ride notes', at: '2026-11-10T08:00:00Z' }), item(last, 3, { label: '#2 Sort the spices', next: 'call' }), item(last, 1.25)];
    const answer = series(
      'day',
      [ratio('r:per_call', { label: 'Cost per call', median: 0.12 }), panel('cost.median.pturn', { label: 'Cost per turn, median', aggregate: 'median', grain: 'pturn', kind: 'items', dots, total_dots: dots.length })],
      shares.map((share, at) => day(at + 1, [share, 1], { n: [at + 4, 1] })),
      { address: `#dash/${address}` },
    );
    const events = strip([['2026-11-03', [2, 0, 1, 0]]]);
    const drill = { point: vi.fn(), item: vi.fn() };
    const screen = await mount(<ViewOn state={readState(address)} answer={answer} events={events} drills={{ rows: undefined, series: drill }} />);
    const surface = screen.getByTestId('dashboard.series.surface');
    await expect.element(surface).toBeVisible();
    const { tip, cross, hotDot } = followed(screen);
    const { left, top, width, height } = boxOf(surface);
    const step = width / shares.length;
    const changes = changesOfCard(FOLLOWS);
    await expect.element(tip).not.toBeVisible();
    expect(cross.query()).toBeNull();

    // In the place of the third day, off its middle, in the panel of the ratio.
    const over = placeOn(2.2, shares.length, 100);
    await pointAt(over);

    expect(cross).toHaveLength(1);
    expect(middle(cross)).toBeCloseTo(left + 2.5 * step, 0);
    const line = boxOf(cross);
    expect(Math.abs(line.top - top) + Math.abs(line.bottom - top - height)).toBeLessThan(2);
    expect(middle(hotDot)).toBeCloseTo(left + 2.5 * step, 0);
    // The dot a point has is 4 px and less of radius; grown, near twice that.
    expect(boxOf(hotDot).width).toBeGreaterThan(14);
    expect(tipHeads()).toEqual([expect.stringMatching(/^Tue 3 Nov( 2026)?$/), '3 events']);
    expect(tipLines()[0]).toBe(`Cost per call: ${figure('share', shares[2])} (2.0×) · n 6`);
    expect(tipLines().at(-1)).toBe('A click sets the time to it');
    expect([boxOf(tip).left, boxOf(tip).top].map(Math.round)).toEqual([over.x + 14, over.y + 14]);

    // The last day's dearest turn, an item's dot in the second panel: the second of the three there, over the day's middle.
    const [zero, , most] = screen.getByTestId('dashboard.series.panel').nth(1).getByTestId('dashboard.series.scale').elements().map((words) => words.getBoundingClientRect());
    const x = left + (last + 0.5) * step;
    const on = { x: Math.round(x), y: Math.round(zero.top + zero.height / 2 - (zero.top - most.top)) };
    await pointAt(on);

    expect(tipHeads().at(-1)).toMatch(/^#2 Sort the spices — 12 Nov( 2026)? 11:00$/);
    expect(tipLines()).toContainEqual(expect.stringMatching(/^> Cost per turn, median: \$3\.00/));
    expect(tipLines().at(-1)).toBe('A click opens this item');
    expect(middle(hotDot)).toBeCloseTo(x, 0);
    // At the chart's right end the panel stands left of the pointer.
    expect(boxOf(tip).right).toBeCloseTo(on.x - 14, 0);

    await pointAt({ x: Math.round(left) + 200, y: Math.round(top) - 40 });
    await expect.element(tip).not.toBeVisible();
    expect(cross.query()).toBeNull();
    expect(hotDot.query()).toBeNull();
    expect(changes()).toBe(0);
  });

  for (const size of [0, 4]) {
    test(`stands where the pointer is at the UI size ${Math.round(zoomOf(size) * 100)} %`, async () => {
      pickSize(size);
      const address = 't=all&by=pturn&p=order&m=cost.sum&m=cost.median&col=none';
      const turns = Array.from({ length: 5 }, (_, at) => ordered(`2026-11-12T${10 + at}:00:00Z`, [at + 1, 1]));
      const answer = series('turn_seq', [panel('cost.sum'), ratio('cost.median', { format: 'usd' })], turns, { address: `#dash/${address}` });
      const screen = await mount(<ViewOn state={readState(address)} answer={answer} />);
      const surface = screen.getByTestId('dashboard.series.surface');
      await expect.element(surface).toBeVisible();
      const { tip, cross } = followed(screen);
      const { left, width } = boxOf(surface);
      // At either end of the fourth turn's place, where a measure left zoomed reads the turn beside it.
      for (const inside of [3.03, 3.97]) {
        const at = placeOn(inside, turns.length, 100);
        await pointAt(at);
        expect(middle(cross)).toBeCloseTo(left + (3.5 * width) / turns.length, 0);
        expect(beside(tip, at.x)).toBeCloseTo(14 * zoomOf(size), 0);
        expect(boxOf(tip).top - at.y).toBeCloseTo(14 * zoomOf(size), 0);
      }
    });
  }
});

describe('Over the rows', () => {
  const COST = answered('cost.sum', 'Cost');
  const CALLS = answered('calls.count', 'Calls', { format: 'count', aggregate: 'count', stacks: false });
  const PROJECTS = 't=all&by=project&m=cost.sum&m=calls.count';

  /** Two projects' cost and Calls, the cost split by Pilot session. */
  const BY_PROJECT: Rows = answerOf(
    [COST, CALLS],
    [
      row('b1', 'Bikes', [1.18, 3], { n: [3, 3], split: [[1.18, 0, 0], null] }),
      row('r1', 'Recipes', [1.11, 13], { n: [13, 13], split: [[0, 0.862, 0.248], null] }),
    ],
    {
      color: {
        key: 'psession',
        label: 'Pilot session',
        values: [
          { key: 's1', label: '#2 Tidy the ride notes', total: 1.18, others: 0 },
          { key: 's2', label: '#2 Sort the spices', total: 0.862, others: 0 },
          { key: 's3', label: 'Project chat', total: 0.248, others: 0 },
        ],
      },
    },
  );

  test('the panel has the row’s figures and the color’s split, over a label its whole name, over the All row its figures; the crosshair is at the same place on every column’s scale', async () => {
    const screen = await mount(<ViewOn state={readState(`${PROJECTS}&col=psession`)} answer={BY_PROJECT} />);
    const recipes = screen.getByTestId('dashboard.row').nth(1);
    await expect.element(recipes).toBeVisible();
    const { tip, cross, crossWords } = followed(screen);
    const changes = changesOfCard(FOLLOWS);
    const chart = screen.getByTestId('dashboard.rows');

    const over = { ...within(recipes.css('rect.bseg').first()), y: Math.round(boxOf(recipes.css('rect.bseg').first()).top) + 5 };
    await pointAt(over);

    expect(tipHeads()).toEqual(['Recipes', 'Cost, by Pilot session']);
    expect(tipLines()).toEqual(['> Cost: $1.11 · n 13', 'Calls: 13 · n 13', '#2 Sort the spices: $0.86 · 78%', 'Project chat: $0.25 · 22%']);
    expect(cross).toHaveLength(2);
    expect(middle(cross.first())).toBeCloseTo(over.x, 0);
    // As far into the second column's bars as into the first's.
    const [cost, calls] = chart.css('line.grid').elements().slice(0, 2).map((rule) => rule.getBoundingClientRect().x + 8);
    expect(middle(cross.last()) - calls).toBeCloseTo(over.x - cost, 0);
    expect(textsOf(crossWords)).toEqual([expect.stringMatching(/^\$\d\.\d\d$/), expect.stringMatching(/^\d+$/)]);

    await pointAt(within(recipes.getByTestId('dashboard.row.label')));
    expect(tipHeads()).toEqual(['Project · Recipes']);
    expect(tipLines()).toEqual([]);
    expect(cross.query()).toBeNull();

    await pointAt(within(screen.getByTestId('dashboard.all.value').first()));
    expect(tipHeads()).toEqual(['All — All time']);
    expect(tipLines()).toEqual(['> Cost: $2.29 · n 16', 'Calls: 16 · n 16']);

    const rows = boxOf(chart);
    await pointAt({ x: Math.round(rows.left) + 200, y: Math.round(rows.bottom) + 200 });
    await expect.element(tip).not.toBeVisible();
    expect(changes()).toBe(0);
  });

  test('the crosshair stands at the pointer at a larger UI size', async () => {
    pickSize(4);
    const screen = await mount(<ViewOn state={readState(`${PROJECTS}&col=none`)} answer={{ ...BY_PROJECT, color: null }} />);
    await expect.element(screen.getByTestId('dashboard.row')).toHaveLength(2);
    const { tip, cross } = followed(screen);
    const bar = boxOf(screen.getByTestId('dashboard.row').first().css('rect.bseg').last());

    const over = { x: Math.round(bar.right - 3), y: Math.round(bar.top + 5) };
    await pointAt(over);

    expect(middle(cross.last())).toBeCloseTo(over.x, 0);
    expect(beside(tip, over.x)).toBeCloseTo(14 * zoomOf(4), 0);
  });

  test('says the row under a pointer that stands still as the rows scroll under it, and goes with a drag', async () => {
    const turns = Array.from({ length: 40 }, (_, at) => row(`t${at}`, `#${at + 1} Sort the spices`, [40 - at], { at: new Date(Date.UTC(2026, 10, 12, 0, 30 * at)).toISOString() }));
    const address = 't=all&by=pturn&m=cost.sum&col=none';
    const answer = answerOf([COST], turns, { address: `#dash/${address}`, by: { key: 'pturn', label: 'Pilot turn', group: 'part' } });
    const screen = await mount(<ViewOn state={readState(address)} answer={answer} />);
    const rows = screen.getByTestId('dashboard.row');
    await expect.element(rows).toHaveLength(40);
    const { tip, cross } = followed(screen);
    const head = (index: number) => textsOf(rows.nth(index).css('[data-testid="dashboard.row.label"], [data-testid="dashboard.row.at"]')).join(' — ');
    const third = within(rows.nth(2));
    await pointAt(third);
    expect(tipHeads()).toEqual([head(2)]);

    // Five rows on, the pointer standing.
    screen.getByTestId('dashboard.main').element().scrollTop += 5 * (boxOf(rows.nth(3)).top - boxOf(rows.nth(2)).top);
    await expect.poll(tipHeads).toEqual([head(7)]);

    await drag([third, { x: third.x, y: third.y + 3 }]);
    await expect.element(tip).not.toBeVisible();
    expect(cross.query()).toBeNull();
    await letGo();
  });
});
