/**
 * A table's rows as they open the drawer on the items behind them (rows-table.tsx; F165.1): by a press
 * anywhere on the row and by its name with the keyboard, the All row on them all and the row of none on its
 * own; and the tint of the row the drawer lists.
 */

import { expect, test, vi } from 'vitest';
import { userEvent } from 'vitest/browser';
import type { Rows } from '@/lib/dashboard/rows-layout';
import { readState } from '@/lib/dashboard/state';
import { ViewOn } from '@/testing/dash';
import { answered, answerOf, row } from '@/testing/dashboard';
import { mount } from '@/testing/mount';

const ROWS = answerOf([answered('cost.sum', 'Cost')], [row('b1', 'Bikes', [1.18]), row('r1', 'Recipes', [1.11]), { ...row('', '(No project)', [0.2]), key: null }]);

/** The table of a view whose drawer lists the row `listed`, as an address writes its key; closed with none. */
const table = (onItems: (row: Rows['rows'][number] | null) => void, listed?: string) => (
  <ViewOn state={readState(`t=all&by=project&p=table&m=cost.sum&col=none${listed === undefined ? '' : `&d=items&sel=${listed}`}`)} answer={ROWS} onItems={onItems} />
);

test('A table’s row lists its items by a press on it and by its name with the keyboard, the All row all of them, and the row of none its own', async () => {
  const onItems = vi.fn();
  const screen = await mount(table(onItems));
  const rows = screen.getByTestId('dashboard.table.row');
  const named = (name: string) => rows.filter({ hasText: name });

  await named('Bikes').getByTestId('dashboard.table.cell').first().click();
  (named('Recipes').getByRole('button').element() as HTMLElement).focus();
  await userEvent.keyboard('{Enter}');
  await screen.getByTestId('dashboard.table.all').click();
  await named('(No project)').click();

  const [bikes, recipes, none] = ROWS.rows;
  expect(onItems.mock.calls).toEqual([[bikes], [recipes], [null], [none]]);
});

test('A table’s row is tinted while the drawer lists its items, and no other is', async () => {
  const screen = await mount(table(vi.fn()));
  const tint = (name: string) => getComputedStyle(screen.getByTestId('dashboard.table.row').filter({ hasText: name }).css('td').first().element()).backgroundColor;
  const plain = tint('Bikes');

  await screen.rerender(table(vi.fn(), 'b1'));

  expect(tint('Bikes')).not.toBe(plain);
  expect(tint('Recipes')).toBe(plain);
});
