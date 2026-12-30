/** Options in the card's head (options.tsx; F164.2): greyed over rows and a table, which have nothing to choose, and saying so; its panel over a series, closed by a press outside it, by Esc and by its cross, and as the view under it goes to one that has nothing to choose. */

import { expect, test } from 'vitest';
import { userEvent } from 'vitest/browser';
import { readState } from '@/lib/dashboard/state';
import { boxOf } from 'pilot-ui/testing/boxes';
import { ViewOn } from '@/testing/dash';
import { answered, answerOf, row } from '@/testing/dashboard';
import { ordered, seriesAt } from '@/testing/dashboard-series';
import { mount } from '@/testing/mount';
import { ShellKeys } from '@/testing/shell-keys';

const TURNS = 't=all&by=pturn&m=cost.sum&col=none';
const ROWS = answerOf([answered('cost.sum', 'Cost')], [row('t1', 'Turn 1', [2]), row('t2', 'Turn 2', [1])], { address: `#dash/${TURNS}`, by: { key: 'pturn', label: 'Pilot turn', group: 'part' } });

const rows = readState(TURNS);
const table = readState('t=all&by=pturn&p=table&m=cost.sum&col=none');
const order = readState('t=all&by=pturn&p=order&m=cost.sum&col=none');
const IN_ORDER = seriesAt(order, [ordered('2026-11-12T10:00:00Z', []), ordered('2026-11-12T10:20:00Z', [])], { 'cost.sum': [2, 1] });

const on = (state: typeof rows) => (
  <>
    <ShellKeys />
    <ViewOn cardHead state={state} answer={state === order ? IN_ORDER : ROWS} />
  </>
);

test('Options is greyed over rows and a table, which have nothing to choose, and its panel closes with a press outside it, Esc and its cross', async () => {
  const screen = await mount(on(rows));
  const options = screen.getByTestId('dashboard.options');
  const panel = screen.getByTestId('dashboard.options.panel');
  const left = (part: string) => boxOf(screen.getByTestId(`dashboard.${part}`)).left;

  // After Relative, before the table's own tools.
  await expect.element(options).toBeVisible();
  expect(left('relative')).toBeLessThan(left('options'));
  for (const [state, presentation] of [[rows, 'rows'], [table, 'table']] as const) {
    await screen.rerender(on(state));
    await expect.element(screen.getByTestId(`dashboard.presentation.${presentation}`)).toHaveAttribute('aria-pressed', 'true');
    await expect.element(options).toHaveAttribute('aria-disabled', 'true');
    await expect.element(options).toHaveAttribute('title', 'Options: rows and a table draw nothing to choose');
    await options.click({ force: true });
    expect(panel.query()).toBeNull();
  }
  expect(left('options')).toBeLessThan(left('copy'));

  await screen.rerender(on(order));
  await expect.element(screen.getByTestId('dashboard.series.panel')).toHaveLength(1);
  await expect.element(options).not.toHaveAttribute('aria-disabled');
  for (const close of [() => screen.getByTestId('dashboard.series.caption').click(), () => userEvent.keyboard('{Escape}'), () => screen.getByTestId('dashboard.options.close').click()]) {
    await options.click();
    await expect.element(panel).toBeVisible();
    await close();
    await expect.element(panel).not.toBeInTheDocument();
  }

  // The view back on a table under it takes the panel away.
  await options.click();
  await expect.element(panel).toBeVisible();
  await screen.rerender(on(table));
  await expect.element(screen.getByTestId('dashboard.table')).toBeVisible();
  expect(panel.query()).toBeNull();
});
