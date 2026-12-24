/**
 * The Rows presentation as it is drawn from its geometry (F163.3), which rows-layout.test.ts has the
 * words of: a row's time under its name, the peers' median under each column, its hover's words with
 * it, and a row that is a button where the view drills into it and none where it does not (F162.3).
 */

import { afterEach, beforeEach, describe, expect, test, vi } from 'vitest';
import '@/components/dashboard/dashboard.css';
import { RowsChart } from '@/components/dashboard/rows-chart';
import type { Rows } from '@/lib/dashboard/rows-layout';
import { answered, answerOf, headsOf, row } from '@/testing/dashboard';
import { mount } from '@/testing/mount';

/** The chart in the view's card. */
const draw = (rows: Rows, onDrill?: (index: number) => void) =>
  mount(
    <div className="dash">
      <div className="dash-main">
        <section className="dash-card">
          <div className="dash-chart">
            <RowsChart rows={rows} heads={headsOf(rows)} relative={false} onDrill={onDrill} />
          </div>
        </section>
      </div>
    </div>,
  );

describe('A view’s rows', () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ['Date'], now: new Date('2026-11-26T12:00:00Z') });
  });

  afterEach(() => {
    vi.useRealTimers();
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
    const screen = await draw(calls, drill);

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
