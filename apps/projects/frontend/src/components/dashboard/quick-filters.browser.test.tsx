/**
 * The quick filters' line as it is drawn (quick-filters.tsx; F162.6), on the quick filters and the
 * counts the test gives: its place, each one's count and amount, one that counts none and is off; the
 * name a pane's foot asks of the one it makes; the dialog a × asks in. What each counts is the
 * server's, and that one is made and removed for everyone is quick-filters.spec.ts's.
 */

import { expect, test } from 'vitest';
import { userEvent } from 'vitest/browser';
import type { QuickFilter } from '@/lib/dashboard/queries';
import { boxOf, textsOf } from 'pilot-ui/testing/boxes';
import { scopeOf } from '@/testing/scope';

/** A quick filter everyone has, of the chip `condition`, its amount the cost. */
const quickFilter = (key: string, name: string, condition: string, over: Partial<QuickFilter> = {}): QuickFilter => ({
  id: `id-${key}`,
  key,
  label: name,
  condition,
  marks: false,
  amount: 'cost',
  note: null,
  offered: true,
  saved_at: '2026-11-20T09:00:00Z',
  ...over,
});

const OFFERED = [
  quickFilter('misses', 'Cache misses', 'miss:1'),
  quickFilter('compactions', 'Compactions', 'compaction:1', { amount: null, note: 'The Calls that follow a compaction of their thread’s context' }),
  quickFilter('outliers', 'Outlier rows', '@outliers', { amount: null, marks: true }),
];

const SESSIONS = [
  { key: 's1', label: '#2 Tidy the ride notes', cost: 1.18, count: 3 },
  { key: 's2', label: '#2 Sort the spices', cost: 1.11, count: 13 },
  { key: 's3', label: 'Project chat', cost: 0.25, count: 3 },
];

test('stand on a line under the chips, each with its count and the amount its figure names; one that counts none takes no press', async () => {
  const { line, quickFilters, quickFilter: named, moves } = await scopeOf('t=all&by=project&m=cost.sum&c=project:b1,r1', {
    offered: OFFERED,
    counts: [
      { key: 'misses', count: 2, amount: 0.49 },
      { key: 'compactions', count: 1, amount: null },
      { key: 'outliers', count: 0, amount: null },
    ],
  });
  await expect.element(quickFilters).toBeVisible();
  const [misses, compactions, outliers] = [named('Cache misses'), named('Compactions'), named('Outlier rows')];
  expect(OFFERED.map(({ label }) => textsOf(named(label).count))).toEqual([['2'], ['1'], ['0']]);
  expect(textsOf(misses.amount)).toEqual(['$0.49']);
  expect(textsOf(compactions.amount)).toEqual([]);
  expect(boxOf(quickFilters).top).toBeGreaterThanOrEqual(boxOf(line).bottom);
  expect(compactions.toggle.element().getAttribute('title')).toMatch(/^The Calls that follow a compaction of their thread’s context\n/);
  await expect.element(misses.toggle).toHaveAttribute('aria-pressed', 'false');

  await expect.element(outliers.toggle).toHaveAttribute('aria-disabled', 'true');
  await outliers.toggle.click({ force: true });
  await expect.element(outliers.toggle).toHaveAttribute('aria-pressed', 'false');
  expect(moves).toEqual([]);
});

test('“Add as quick filter” in a dimension’s pane asks a name, filled with its chip’s words and focused; Esc goes back to the pane’s foot', async () => {
  const scope = await scopeOf('t=all&by=project&m=cost.sum', { values: [{ key: 'chat', label: 'Pilot’s chats', cost: 0.25, count: 3 }] });
  const { pane, name } = scope;
  await scope.addFilter.click();
  await scope.dimensions('Attributes').getByText('Source', { exact: true }).click();
  await pane.values.getByRole('checkbox').click();
  await pane.mark.click();
  await pane.quickFilter.click();

  await expect.element(name.field).toHaveValue('Source: Pilot’s chats');
  await expect.element(name.field).toHaveFocus();
  await userEvent.keyboard('{Escape}');
  await expect.element(name.field).not.toBeInTheDocument();
  await expect.element(pane.apply).toBeVisible();
});

test('“Add as quick filter” fills the name with every value ticked in the pane, cut to the 60 characters a name takes, and Save makes it under that name', async () => {
  const scope = await scopeOf('t=all&by=call&m=cost.sum', { values: SESSIONS });
  const { pane, name, made } = scope;
  await scope.addFilter.click();
  await scope.dimensions('Parts').getByText('Pilot session', { exact: true }).click();
  for (const { label } of SESSIONS) await pane.values.filter({ hasText: label }).getByRole('checkbox').click();
  await pane.quickFilter.click();

  const cut = 'Pilot session: #2 Tidy the ride notes, #2 Sort the spices,…';
  await expect.element(name.field).toHaveValue(cut);
  await name.save.click();
  expect(made.mock.calls.map(([{ label }]) => label)).toEqual([cut]);
});

test('one’s × asks in a dialog that names it before it is removed, for everyone', async () => {
  const { quickFilter: named, dialog, removed } = await scopeOf('t=all&by=project&m=cost.sum', { offered: OFFERED });
  const compactions = named('Compactions');
  await compactions.root.hover();
  await compactions.remove.click();
  await expect.element(dialog.title).toHaveTextContent('Remove the quick filter "Compactions"?');
  expect(removed).not.toHaveBeenCalled();

  await dialog.confirm.click();

  expect(removed.mock.calls.map(([quickFilter]) => quickFilter)).toEqual([OFFERED[1]]);
  removed.mock.calls[0][1]();
  await expect.element(dialog.root).not.toBeInTheDocument();
});
