/**
 * The rows by Call (F165.2), a press on which reads the call's conversation: the transcript's sign after
 * each label, at rest and under the pointer, a press and Enter each the row's own, the pointer's panel gone
 * with it; a row that reads no conversation has no sign.
 */

import { expect, test, vi } from 'vitest';
import { userEvent, type Locator } from 'vitest/browser';
import { RowsChart } from '@/components/dashboard/rows-chart';
import type { RowsDrill } from '@/hooks/use-drills';
import type { Rows } from '@/lib/dashboard/rows-layout';
import { Dash } from '@/testing/dash';
import { answered, answerOf, headsOf, row, WORDS } from '@/testing/dashboard';
import { mount } from '@/testing/mount';

const COST = [answered('cost.sum', 'Cost')];

/** The rows by Call, each of a conversation. */
const CALLS = answerOf(COST, [row('7', 'Call 1', [1.05], { conversation: 'c2' }), row('8', 'Call 4', [0.25], { conversation: 'c1' }), row('9', 'Call 6', [0.24], { conversation: 'c1' })], { by: { key: 'call', label: 'Call', group: 'part' } });

const draw = (rows: Rows, onDrill: RowsDrill) =>
  mount(
    <Dash>
      <RowsChart rows={rows} heads={headsOf(rows)} words={WORDS} relative={false} onLit={undefined} onDrill={onDrill} selection={null} onItems={undefined} focus={undefined} />
    </Dash>,
  );

/** The transcript's signs drawn in `of`: of the two of a row, at its label at rest and at the one under the pointer, the one shown. */
const signsIn = (of: Locator) => of.getByTestId('dashboard.transcript-sign').elements().filter((sign) => sign.checkVisibility());

test('A row by Call carries the transcript’s sign at rest and under the pointer; a press on it and Enter are the row’s, the pointer’s panel gone', async () => {
  const drill = vi.fn();
  const screen = await draw(CALLS, (index) => () => drill(index));
  const rows = screen.getByTestId('dashboard.row');
  await expect.element(rows).toHaveLength(3);
  expect(signsIn(screen.getByTestId('dashboard.rows'))).toHaveLength(3);
  const first = rows.first();
  await first.hover();
  await expect.element(screen.getByTestId('dashboard.tip')).toBeVisible();
  expect(signsIn(first)).toHaveLength(1);

  await first.getByTestId('dashboard.row.value').click();

  expect(drill.mock.calls).toEqual([[0]]);
  await expect.element(screen.getByTestId('dashboard.tip')).not.toBeVisible();

  (first.element() as SVGElement).focus();
  await userEvent.keyboard('{Enter}');
  expect(drill.mock.calls).toEqual([[0], [0]]);
});

test('A row that reads no conversation carries no transcript’s sign, and drills', async () => {
  const drill = vi.fn();
  const rows = answerOf(COST, [row('c1', 'Sort the spices', [0.85]), row('c2', 'Tidy the ride notes', [1.18])], { by: { key: 'conversation', label: 'Conversation', group: 'part' } });
  const screen = await draw(rows, (index) => () => drill(index));

  await expect.element(screen.getByTestId('dashboard.row')).toHaveLength(2);
  expect(screen.getByTestId('dashboard.transcript-sign').query()).toBeNull();

  await screen.getByRole('button', { name: 'Tidy the ride notes' }).click();
  expect(drill.mock.calls).toEqual([[1]]);
});
