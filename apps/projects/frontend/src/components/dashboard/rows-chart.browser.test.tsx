/**
 * The Rows presentation as it is drawn from its geometry (F163.3), which rows-layout.test.ts has the
 * words of: a row's time under its name, the peers' median under each column, its hover's words with
 * it, and a row that is a button where the view drills into it and none where it does not (F162.3);
 * the color's split and its legend, a label cut to its room as a canvas measures it, whole in the
 * pointer's panel over it, the headings in sight while the rows scroll, an empty scope, and past 40
 * rows Show all; and the chart in a page that is hidden and shown again.
 */

import { beforeEach, describe, expect, test, vi } from 'vitest';
import { page } from 'vitest/browser';
import { RowsChart } from '@/components/dashboard/rows-chart';
import type { RowsDrill } from '@/hooks/use-drills';
import type { Rows } from '@/lib/dashboard/rows-layout';
import { boxOf, textsOf } from 'pilot-ui/testing/boxes';
import { stopClock } from 'pilot-ui/testing/clock';
import { hidePage, showPage } from 'pilot-ui/testing/hiding';
import { Dash } from '@/testing/dash';
import { answered, answerOf, DIMENSIONS, headsOf, MEASURES, row } from '@/testing/dashboard';
import { mount } from '@/testing/mount';

const COST = answered('cost.sum', 'Cost');
const CALLS = answered('calls.count', 'Calls', { format: 'count', aggregate: 'count' });

/** As many Calls, the dearest first. */
const callsOf = (count: number) => Array.from({ length: count }, (_, index) => row(`c${index}`, `Call ${index + 1}`, [(count - index) / 100, 1]));

/** The chart in the view's card. */
const chartOf = (rows: Rows, onDrill?: RowsDrill) => (
  <Dash>
    <RowsChart rows={rows} heads={headsOf(rows)} words={{ dimensions: DIMENSIONS, measures: MEASURES, time: undefined }} relative={false} onLit={undefined} onDrill={onDrill} selection={null} onItems={undefined} focus={undefined} />
  </Dash>
);
const draw = (rows: Rows, onDrill?: RowsDrill) => mount(chartOf(rows, onDrill));

describe('A view’s rows', () => {
  beforeEach(() => {
    stopClock('2026-11-26T12:00:00Z');
  });

  test('draw each row’s time under its name, and each measure’s median under the rows, its hover saying what the peers are', async () => {
    const over = '2 ended Pilot sessions';
    const screen = await draw(
      answerOf(
        [answered('cost.sum', 'Cost', { median: 1.1426375, over }), answered('calls.count', 'Calls', { format: 'count', aggregate: 'count', median: 8, over })],
        [row('s1', '#2 Tidy the ride notes', [1.178595, 3], { at: '2026-11-07T08:52:00Z' }), row('s2', '#2 Sort the spices', [1.10668, 13], { at: '2026-11-08T23:05:00Z' })],
      ),
    );

    await expect.element(screen.getByTestId('dashboard.row.at').nth(1)).toHaveTextContent('9 Nov 00:05');
    const [labels, times, medians] = ['dashboard.row.label', 'dashboard.row.at', 'dashboard.median'].map((id) => screen.getByTestId(id).elements());
    expect(times.map((time) => time.textContent)).toEqual(['7 Nov 09:52', '9 Nov 00:05']);
    for (const [index, time] of times.entries()) expect(time.getBoundingClientRect().top).toBeGreaterThanOrEqual(labels[index].getBoundingClientRect().bottom - 2);
    expect(medians.map((median) => median.textContent)).toEqual(['median $1.14', 'median 8']);
    expect(medians.map((median) => median.parentElement!.querySelector(':scope > title')!.textContent)).toEqual(Array(2).fill("the peers' median, over 2 ended Pilot sessions"));
    for (const median of medians) expect(median.getBoundingClientRect().top).toBeGreaterThanOrEqual(times[1].getBoundingClientRect().bottom);
  });
});

describe('A row', () => {
  const calls = answerOf([answered('cost.sum', 'Cost')], [row('c1', 'Call 1', [1.0535]), row('c2', 'Call 2', [0.24])]);

  test('is a button where the view drills into its value, the row by its place', async () => {
    const drill = vi.fn();
    const screen = await draw(calls, (index) => () => drill(index));

    await screen.getByRole('button', { name: 'Call 2' }).click();

    expect(drill.mock.calls).toEqual([[1]]);
  });

  test('is no button where the view drills into nothing', async () => {
    const screen = await draw(calls);

    await expect.element(screen.getByTestId('dashboard.row')).toHaveLength(2);
    for (const each of screen.getByTestId('dashboard.row').elements()) {
      expect(each).not.toHaveAttribute('role');
      expect(each).not.toHaveAttribute('tabindex');
      expect(each).not.toHaveClass('drill');
    }
  });
});

describe('The rows', () => {
  test('split by a color draw each bar in the color’s values, which the legend names with their amounts and shares', async () => {
    const rows = [row('bikes', 'Bikes', [1.18], { split: [[1.18, 0, 0]] }), row('recipes', 'Recipes', [1.11], { split: [[0, 0.86, 0.25]] })];
    const color = {
      key: 'psession',
      label: 'Pilot session',
      values: [
        { key: 's1', label: '#2 Tidy the ride notes', total: 1.18, others: 0 },
        { key: 's2', label: '#2 Sort the spices', total: 0.86, others: 0 },
        { key: 's3', label: 'Project chat', total: 0.25, others: 0 },
      ],
    };
    const screen = await draw(answerOf([COST], rows, { color }));

    await expect.element(screen.getByTestId('dashboard.legend').css('.lbl')).toHaveTextContent('Pilot session, by Cost');
    expect(textsOf(screen.getByTestId('dashboard.legend.value'))).toEqual(['#2 Tidy the ride notes$1.18 · 52%', '#2 Sort the spices$0.86 · 38%', 'Project chat$0.25 · 11%']);
    const fills = (key: string) => screen.css(`[data-key="${key}"] rect.bseg`).elements().map((rect) => (rect as SVGRectElement).style.fill);
    await expect.poll(() => fills('bikes')).toEqual(['var(--series-0)']);
    expect(fills('recipes')).toEqual(['var(--series-1)', 'var(--series-2)']);
  });

  test('have a label cut to its room, its whole name in the pointer’s panel over it, and one with the room whole', async () => {
    await page.viewport(1000, 800);
    const rows = [
      row('spices', 'Sort the spices', [0.9, 3, 0.3], { at: '2026-11-07T08:52:00Z' }),
      row('explore', 'Explore · Find where the jars are counted', [0.2, 2, 0.1], { at: '2026-11-07T08:53:00Z' }),
    ];
    const screen = await draw(answerOf([COST, CALLS, answered('cost.median.call', 'Cost per call, median', { aggregate: 'median' })], rows, { by: { key: 'conversation', label: 'Conversation', group: 'part' } }));

    const label = screen.getByTestId('dashboard.row.label').last();
    await expect.element(label).toMatchTextContent(/^Explore · Find.*…$/);
    // Within the label's column: short of the row's n, which stands at the column's end.
    const extent = (text: Element) => (text as SVGTextElement).getBBox();
    const drawn = extent(label.element());
    const n = extent(screen.getByTestId('dashboard.row').last().css('text[text-anchor="end"]').element());
    expect(drawn.x + drawn.width).toBeLessThanOrEqual(n.x - 8);
    await expect.element(screen.getByTestId('dashboard.row.label').first()).toHaveTextContent('Sort the spices');
    // By its row, since the label at rest gives way to the one under the pointer as the pointer comes.
    await screen.getByTestId('dashboard.row').last().hover({ position: { x: 40, y: 12 } });
    await expect.element(screen.getByTestId('dashboard.tip').css('.t')).toMatchTextContent(/^Conversation · Explore · Find where the jars are counted — /);
  });

  test('of an empty scope keep their headings and say there is nothing', async () => {
    const screen = await draw(answerOf([COST, CALLS], []));
    await expect.element(screen.getByTestId('dashboard.empty')).toHaveTextContent('Nothing in this scope');
    expect(textsOf(screen.getByTestId('dashboard.heads.measure'))).toEqual(['Cost', 'Calls']);
    await expect.element(screen.getByTestId('dashboard.row')).not.toBeInTheDocument();
  });

  test('past 40 are the first 40, and with Show all the first 1,000', async () => {
    const screen = await draw(answerOf([COST], callsOf(1_203)));
    const rows = screen.getByTestId('dashboard.row');
    const cut = screen.getByTestId('dashboard.cut');
    await expect.element(rows).toHaveLength(40);
    await expect.element(cut).toMatchTextContent(/^The first 40 of 1,203 rows, in this order/);
    // Its own click, which returns with the rows drawn: a thousand take a loaded node longer than a
    // press of the mouse waits for its answer.
    (cut.getByRole('button').element() as HTMLElement).click();
    await expect.element(rows).toHaveLength(1_000);
    await expect.element(cut).toMatchTextContent('(show all: at most 1,000)');
  });
});

test('the headings stay in sight while the rows scroll', async () => {
  await page.viewport(1280, 560);
  const screen = await draw(answerOf([COST, CALLS], callsOf(1_203)));
  await expect.element(screen.getByTestId('dashboard.row')).toHaveLength(40);
  const main = screen.getByTestId('dashboard.main');
  main.element().scrollTop = 600;
  expect(main.element().scrollTop).toBeCloseTo(600, 0);

  const head = screen.getByTestId('dashboard.measure').first();
  await expect.element(head).toMatchTextContent(/^Cost/);
  await expect.poll(() => Math.round(boxOf(head).top - boxOf(main).top)).toBeLessThan(24);
  await expect.element(head).toBeInViewport();
});

describe('In a page hidden and shown again', () => {
  test('the rows are the same ones, on the answer that came meanwhile, at the width the window then has', async () => {
    const screen = await draw(answerOf([COST, CALLS], callsOf(3)));
    const chart = screen.getByTestId('dashboard.rows');
    await expect.element(chart).toBeVisible();
    const [stood, was] = [chart.element(), boxOf(chart).width];

    await hidePage();
    expect(chart.element()).toBe(stood);
    await screen.rerender(chartOf(answerOf([COST, CALLS], callsOf(5))));
    expect(chart.element()).toBe(stood);
    expect(screen.getByTestId('dashboard.row').elements()).toHaveLength(5);
    await showPage();
    expect(chart.element()).toBe(stood);
    expect(boxOf(chart).width).toBe(was);

    await hidePage();
    await page.viewport(1000, 720);
    await showPage();
    await expect.poll(() => boxOf(chart).width).toBe(was - 280);
    expect(chart.element()).toBe(stood);
  });

  test('a chart that came meanwhile is drawn as the page is shown', async () => {
    await hidePage();
    const screen = await draw(answerOf([COST, CALLS], callsOf(3)));
    expect(screen.getByTestId('dashboard.rows').query()).toBeNull();
    await showPage();
    await expect.element(screen.getByTestId('dashboard.rows')).toBeVisible();
  });
});
