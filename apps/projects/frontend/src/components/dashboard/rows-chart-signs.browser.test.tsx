/**
 * What a row of the Rows presentation does by a sign of its own (row-control.tsx), there under the pointer
 * and by the keyboard: the focus's ring (F164.7), on a value of a part a view can be opened on, at rest on
 * the row that holds the focus, which it drops; and the items' (F165.1), with the All row, which opens the
 * drawer on them all. The ring's rules are focus.test.ts's, the label cut short of it rows-focus.test.ts's.
 */

import { describe, expect, test, vi } from 'vitest';
import { page, userEvent } from 'vitest/browser';
import { RowsChart } from '@/components/dashboard/rows-chart';
import type { RowsDrill } from '@/hooks/use-drills';
import type { FocusMoves } from '@/hooks/use-focus';
import type { Rows } from '@/lib/dashboard/rows-layout';
import { Dash } from '@/testing/dash';
import { answered, answerOf, headsOf, row, withFocus, WORDS } from '@/testing/dashboard';
import { mount } from '@/testing/mount';

const COST = answered('cost.sum', 'Cost');
const SPICES = '#2 Sort the spices';
const CHAT = 'Project chat';
const RIDES = '#2 Tidy the ride notes';

/** The Pilot sessions, the one of the key `focus` holding the focus, which the rows stand in the order of. */
const sessions = (focus: string | null = null) => {
  const rows = [row('s1', RIDES, [1.18]), row('s2', SPICES, [0.86]), row('s3', CHAT, [0.25])].map((each) => ({ ...each, focus: each.key === focus }));
  return answerOf([COST], rows.sort((a, b) => Number(b.focus) - Number(a.focus)), { by: { key: 'psession', label: 'Pilot session', group: 'part' } });
};

/** The rows in their card, by their parts, and what the signs of a row and All do, as calls. */
async function drawn(rows: Rows, onDrill?: RowsDrill) {
  const focus = { open: vi.fn<FocusMoves['open']>(), drop: vi.fn<FocusMoves['drop']>(), opening: false };
  const onItems = vi.fn<(row: Rows['rows'][number] | null) => void>();
  const screen = await mount(
    <Dash>
      <RowsChart rows={rows} heads={headsOf(rows)} words={withFocus(WORDS)} relative={false} onLit={undefined} onDrill={onDrill} selection={null} onItems={onItems} focus={focus} />
    </Dash>,
  );
  const all = screen.getByTestId('dashboard.row');
  await expect.element(all).toHaveLength(rows.rows.length);
  const named = (label: string) => all.filter({ has: page.getByTestId('dashboard.row.label').getByText(label, { exact: true }) });
  return {
    focus,
    onItems,
    rings: screen.getByTestId('dashboard.focus-ring'),
    row: named,
    ring: (label: string) => named(label).getByTestId('dashboard.focus-ring'),
    items: (label: string) => named(label).getByTestId('dashboard.row.items'),
    all: screen.getByTestId('dashboard.all'),
    tip: screen.getByTestId('dashboard.tip'),
  };
}

describe('A row’s ring', () => {
  test('shows under the pointer, its title in the place of the pointer’s panel over it, and opens the view on its value', async () => {
    const { focus, rings, row, ring, tip } = await drawn(sessions());
    expect(rings.elements()).toHaveLength(3);
    await expect.element(ring(SPICES)).not.toBeVisible();

    await row(SPICES).hover();
    await expect.element(ring(SPICES)).toBeVisible();
    await expect.element(ring(RIDES)).not.toBeVisible();
    await expect.element(ring(SPICES)).toHaveAccessibleName('Focus on this Pilot session: open the view on it');
    await expect.element(tip).toBeVisible();
    await ring(SPICES).hover();
    await expect.element(tip).not.toBeVisible();
    await ring(SPICES).click();

    expect(focus.open.mock.calls).toEqual([['psession', 's2', SPICES]]);
    expect(focus.drop).not.toHaveBeenCalled();
  });

  test('at rest stands on the row that holds the focus, and drops it', async () => {
    const { focus, ring } = await drawn(sessions('s3'));
    await expect.element(ring(CHAT)).toBeVisible();
    await expect.element(ring(CHAT)).toHaveAccessibleName('The focus. A click drops it; the drill path and the filters stay');
    await expect.element(ring(SPICES)).not.toBeVisible();

    await ring(CHAT).click();

    expect(focus.drop).toHaveBeenCalledTimes(1);
    expect(focus.open).not.toHaveBeenCalled();
  });

  test('is reached from its row by the keyboard, and pressed there drills nowhere', async () => {
    const drill = vi.fn();
    const { focus, row, ring } = await drawn(sessions(), (index) => () => drill(index));
    // The pointer stands on the row: without it there the focus passes the ring by.
    await row(RIDES).hover();
    (row(RIDES).element() as SVGGElement).focus();
    await userEvent.keyboard('{Tab}');
    await expect.element(ring(RIDES)).toHaveFocus();
    await expect.element(ring(RIDES)).toBeVisible();
    await userEvent.keyboard('{Enter}');

    expect(focus.open.mock.calls).toEqual([['psession', 's1', RIDES]]);
    expect(drill).not.toHaveBeenCalled();
  });

  test('is on no value of a part with no things', async () => {
    const { rings, row: named } = await drawn(answerOf([COST], [row('c1', 'Sort the spices', [0.85])], { by: { key: 'conversation', label: 'Conversation', group: 'part' } }));
    await named('Sort the spices').hover();
    expect(rings.elements()).toHaveLength(0);
  });
});

test('A row’s sign of its items shows under the pointer, its title in the place of the pointer’s panel over it, and opens the drawer on them, as All does on them all', async () => {
  const rows = sessions();
  const { onItems, row, items, all, tip } = await drawn(rows);
  await expect.element(items(SPICES)).not.toBeVisible();

  await row(SPICES).hover();
  await expect.element(items(SPICES)).toBeVisible();
  await expect.element(items(SPICES)).toHaveAccessibleName('The items behind this row');
  await expect.element(tip).toBeVisible();
  await items(SPICES).hover();
  await expect.element(tip).not.toBeVisible();
  await items(SPICES).click();
  await all.click();

  expect(onItems.mock.calls).toEqual([[rows.rows[1]], [null]]);
});
