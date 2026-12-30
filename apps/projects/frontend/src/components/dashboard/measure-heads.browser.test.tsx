/** A measure's heading over its column (measure-heads.tsx; F163.4): the menu's sign and a × under the pointer, the × removing its measure, the last measure having none. The sort that goes with the measure is measures.test.ts's. */

import { expect, test, vi } from 'vitest';
import { RowsChart } from '@/components/dashboard/rows-chart';
import type { Heads } from '@/hooks/use-measure-heads';
import { textsOf } from 'pilot-ui/testing/boxes';
import { Dash } from '@/testing/dash';
import { answered, answerOf, DIMENSIONS, headsOf, MEASURES, row } from '@/testing/dashboard';
import { mount } from '@/testing/mount';

const COST = answered('cost.sum', 'Cost');
const CALLS = answered('calls.count', 'Calls', { format: 'count', aggregate: 'count' });

test('has the menu’s sign and a × under the pointer, the × removing its measure, the last measure having none', async () => {
  const remove = vi.fn<Heads['remove']>();
  const drawn = (measures: (typeof COST)[]) => {
    const rows = answerOf(measures, [row('recipes', 'Recipes', measures.map(() => 2))]);
    return (
      <Dash>
        <RowsChart rows={rows} heads={headsOf(rows, { remove })} words={{ dimensions: DIMENSIONS, measures: MEASURES, time: undefined }} relative={false} onLit={undefined} onDrill={undefined} selection={null} onItems={undefined} focus={undefined} />
      </Dash>
    );
  };
  const screen = await mount(drawn([COST, CALLS]));
  const names = screen.getByTestId('dashboard.heads.measure');
  await expect.element(names).toHaveLength(2);
  expect(textsOf(names)).toEqual(['Cost', 'Calls']);
  const calls = screen.getByTestId('dashboard.measure').last();
  const [menu, x] = [calls.getByTestId('dashboard.measure.menu'), calls.getByTestId('dashboard.measure.remove')];
  await expect.element(menu).not.toBeVisible();
  await expect.element(x).not.toBeVisible();

  await calls.hover();
  await expect.element(menu).toBeVisible();
  await expect.element(x).toBeVisible();
  await x.click();
  expect(remove.mock.calls).toEqual([[1]]);

  await screen.rerender(drawn([COST]));
  await expect.element(names).toHaveTextContent('Cost');
  await screen.getByTestId('dashboard.measure').hover();
  await expect.element(screen.getByTestId('dashboard.measure.menu')).toBeVisible();
  await expect.element(screen.getByTestId('dashboard.measure.remove')).not.toBeInTheDocument();
});
