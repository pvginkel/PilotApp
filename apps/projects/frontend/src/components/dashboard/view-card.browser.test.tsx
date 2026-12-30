/**
 * What a view draws in its card and the boxes it stands in (view-card.tsx; F163.3): the By's rows as
 * a table, its columns table.test.ts's, which scrolls inside the card, its headings in sight; the
 * legend where the view has a color; and a view in lanes, which are drawn elsewhere, on its rows.
 */

import { describe, expect, test, vi } from 'vitest';
import { commands, page } from 'vitest/browser';
import type { Rows } from '@/lib/dashboard/rows-layout';
import { readState } from '@/lib/dashboard/state';
import { boxOf, textsOf } from 'pilot-ui/testing/boxes';
import { ViewOn } from '@/testing/dash';
import { answered, answerOf, dimension, DIMENSIONS, MEASURES, row, WORDS } from '@/testing/dashboard';
import { mount } from '@/testing/mount';

const COST = answered('cost.sum', 'Cost');
const CALLS = answered('calls.count', 'Calls', { format: 'count', aggregate: 'count', stacks: false });

/** The Pilot sessions as a color, each its cost over the whole view. */
const SESSIONS: Rows['color'] = {
  key: 'psession',
  label: 'Pilot session',
  values: [
    { key: 's1', label: '#2 Tidy the ride notes', total: 1.18, others: 0 },
    { key: 's2', label: '#2 Sort the spices', total: 0.86, others: 0 },
    { key: 's3', label: 'Project chat', total: 0.25, others: 0 },
  ],
};

/** Two projects' cost and Calls, the cost split by Pilot session. */
const PROJECTS = answerOf(
  [COST, CALLS],
  [
    row('b1', 'Bikes', [1.18, 3], { n: [3, 3], split: [[1.18, 0, 0], null] }),
    row('r1', 'Recipes', [1.11, 13], { n: [13, 13], split: [[0, 0.86, 0.25], null] }),
  ],
  { color: SESSIONS, all: { values: [2.29, 16], n: [16, 16], split: [[1.18, 0.86, 0.25], null], marks: null } },
);

describe('A view as a table', () => {
  test('has the By’s rows under the All row, each measure’s figure and its n, the share and the color’s split', async () => {
    const screen = await mount(<ViewOn state={readState('t=all&by=project&p=table&m=cost.sum&m=calls.count&col=psession')} answer={PROJECTS} />);
    const rows = screen.getByTestId('dashboard.table.row');
    await expect.element(rows).toHaveLength(2);
    expect(screen.getByTestId('dashboard.row').query()).toBeNull();
    expect(screen.getByTestId('dashboard.legend').query()).toBeNull();

    await expect.element(screen.getByTestId('dashboard.heads.by')).toHaveTextContent('Project');
    expect(textsOf(screen.getByTestId('dashboard.heads.measure'))).toEqual(['Cost', 'Calls']);
    expect(textsOf(screen.getByTestId('dashboard.table.head'))).toEqual(['n', 'n', 'Share', '#2 Tidy the ride notes', '#2 Sort the spices', 'Project chat']);
    const all = screen.getByTestId('dashboard.table.all');
    await expect.element(all.css('td').first()).toHaveTextContent('All · 2');
    const cells = (line: typeof all) => textsOf(line.getByTestId('dashboard.table.cell'));
    expect(cells(all)).toEqual(['$2.29', '16', '16', '16', '100%', '$1.18', '$0.86', '$0.25']);
    expect(textsOf(screen.getByTestId('dashboard.table.row.label'))).toEqual(['Bikes', 'Recipes']);
    expect(cells(rows.first()).slice(0, 5)).toEqual(['$1.18', '3', '3', '3', '52%']);
    expect(cells(rows.last())[2]).toBe('13');
  });

  test('scrolls both ways inside the card, its headings in sight, the main area standing still', async () => {
    await page.viewport(1000, 480);
    await commands.desktopScreen();
    const measures = [COST, answered('tokens.sum', 'Tokens'), answered('misses.sum', 'Cache misses'), answered('ctx.max', 'Context, largest'), CALLS, answered('cost.median.call', 'Cost per call, median'), answered('r:overhead', 'Overhead ratio')];
    const calls = Array.from({ length: 16 }, (_, index) => row(`c${index}`, `Call ${index + 1}`, measures.map(() => 1)));
    const screen = await mount(<ViewOn state={readState('t=all&by=call&p=table&m=cost.sum&col=psession')} answer={answerOf(measures, calls, { color: SESSIONS })} />);
    await expect.element(screen.getByTestId('dashboard.table.row')).toHaveLength(16);
    const table = screen.getByTestId('dashboard.table').element();
    const main = screen.getByTestId('dashboard.main').element();
    expect({ down: table.scrollHeight > table.clientHeight, sideways: table.scrollWidth > table.clientWidth }).toEqual({ down: true, sideways: true });
    expect(main.scrollHeight - main.clientHeight).toBe(0);

    table.scrollTo(60, 120);

    await expect.poll(() => Math.round(boxOf(screen.getByTestId('dashboard.heads.by')).top)).toBe(Math.round(table.getBoundingClientRect().top));
    expect([table.scrollTop, table.scrollLeft]).toEqual([120, 60]);
  });
});

test('a view’s rows have a legend where it has a color, and none where it has none', async () => {
  const state = readState('t=all&by=project&m=cost.sum&m=calls.count&col=none');
  const screen = await mount(<ViewOn state={state} answer={{ ...PROJECTS, color: null }} />);
  await expect.element(screen.getByTestId('dashboard.row')).toHaveLength(2);
  expect(screen.getByTestId('dashboard.legend').query()).toBeNull();
  await screen.rerender(<ViewOn state={{ ...state, color: 'psession' }} answer={PROJECTS} />);
  await expect.element(screen.getByTestId('dashboard.legend').css('.lbl')).toHaveTextContent('Pilot session, by Cost');
});

test('a view in lanes, which are drawn elsewhere, opens on its rows, a press on a row’s ring opening the view on it', async () => {
  const open = vi.fn();
  const answer = answerOf([COST, answered('r:overhead', 'Overhead ratio', { format: 'share', aggregate: null, stacks: false })], [row('b1', 'Bikes', [1.18, 2.5], { split: [[1.18], null] }), row('r1', 'Recipes', [1.11, 1.5], { split: [[1.11], null] })], {
    color: { key: 'source', label: 'Source', values: [{ key: 'chat', label: 'Chat', total: 2.29, others: 0 }] },
  });
  const words = { ...WORDS, dimensions: { ...DIMENSIONS, dimensions: [dimension('project', 'part', { label: 'Project', one: 'project', focus: true })] }, measures: MEASURES };
  const screen = await mount(
    <ViewOn state={readState('t=all&by=project&p=lanes&m=cost.sum&m=r:overhead&col=source')} answer={answer} words={words} focus={{ open, drop: vi.fn(), opening: false }} />,
  );

  const rows = screen.getByTestId('dashboard.row');
  await expect.element(rows).toHaveLength(2);
  expect(textsOf(screen.getByTestId('dashboard.heads.measure'))).toEqual(['Cost', 'Overhead ratio']);
  await expect.element(rows.first().getByTestId('dashboard.row.value').first()).toHaveTextContent('$1.18');
  await expect.element(screen.getByTestId('dashboard.legend')).toBeVisible();
  await rows.first().hover();
  await rows.first().getByTestId('dashboard.focus-ring').click();
  expect(open.mock.calls).toEqual([['project', 'b1', 'Bikes']]);
});
