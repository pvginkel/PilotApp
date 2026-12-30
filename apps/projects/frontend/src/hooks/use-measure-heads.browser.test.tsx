/**
 * A measure's heading dragged to move its column, in the rows and in a table (F163.4, F164.1): its
 * name follows the pointer and a line marks the drop, both drawn by hand as each move is handled; the
 * rows keep their sort, Esc puts the column back, and an answer read again under the drag, as the
 * walk's event brings one, leaves it as it is, the next move still finding its drop (V07). In a table a
 * heading sorts and removes its column too, and its panel is not cut by the table's scroll. What a
 * move makes of the measures is measures.test.ts's, and that the walk's event draws a view anew in
 * place tests/dashboard/kept-current.spec.ts's.
 */

import { expect, test, vi } from 'vitest';
import { page, userEvent, type Locator } from 'vitest/browser';
import { HeadPanelBody } from '@/components/dashboard/measure-heads';
import type { Heads } from '@/hooks/use-measure-heads';
import type { ViewState } from '@/lib/dashboard/state';
import { boxOf, textsOf } from 'pilot-ui/testing/boxes';
import { HeadedView } from '@/testing/dash';
import { answerAt } from '@/testing/dashboard';
import { mount } from '@/testing/mount';

const TWO = {
  Bikes: { 'cost.sum': 1.18, 'calls.count': 3, 'turns.count': 1 },
  Recipes: { 'cost.sum': 1.11, 'calls.count': 13, 'turns.count': 4 },
};
/** The same two and two more, as a later answer has them. */
const FOUR = { ...TWO, Rides: { 'cost.sum': 1.18, 'calls.count': 3, 'turns.count': 1 }, Pantry: { 'cost.sum': 1.11, 'calls.count': 13, 'turns.count': 4 } };

const figures = (of: typeof TWO) => (state: ViewState) => answerAt(state, of);

/** The view at `from` by project, and what a test reads and does of its headings; `again()` draws it on another answer of the same state. */
async function viewAt(from: string, panel?: Heads['panel']) {
  const onState = vi.fn<(state: string, replace: boolean) => void>();
  const drawn = (of: typeof TWO) => <HeadedView from={from} answer={figures(of)} onState={onState} panel={panel} />;
  const screen = await mount(drawn(TWO));
  return {
    screen,
    onState,
    names: screen.getByTestId('dashboard.heads.measure'),
    head: (name: string) => screen.getByTestId('dashboard.measure').filter({ has: page.getByText(name, { exact: true }) }),
    ghost: screen.getByTestId('dashboard.drag-ghost'),
    mark: screen.getByTestId('dashboard.drop-mark'),
    again: () => screen.rerender(drawn(FOUR)),
  };
}

const middle = (locator: Locator) => {
  const { left, top, width, height } = boxOf(locator);
  return { x: left + width / 2, y: top + height / 2 };
};

/** The mouse moved from `from` to `to` in as many `steps`. */
const moves = (from: { x: number; y: number }, to: { x: number; y: number }, steps: number) =>
  Array.from({ length: steps }, (_, step) => ({ coords: { x: from.x + ((to.x - from.x) * (step + 1)) / steps, y: from.y + ((to.y - from.y) * (step + 1)) / steps } }));

/** The mouse over the left edge of the heading `over`, in steps from `from`. */
function movesOver(from: { x: number; y: number }, over: Locator) {
  const { left, top, height } = boxOf(over);
  return moves(from, { x: left + 2, y: top + height / 2 }, 5);
}

/** A press on the name of `heading` lifted past 4 px and dragged over the left edge of `over`, the button held. */
async function dragOver(heading: Locator, over: Locator): Promise<void> {
  const from = middle(heading.getByTestId('dashboard.measure.sort'));
  const lifted = { x: from.x + 12, y: from.y + 6 };
  await userEvent.pointer([{ coords: from, keys: '[MouseLeft>]' }, ...moves(from, lifted, 3), ...movesOver(lifted, over)]);
}

const letGo = () => userEvent.pointer('[/MouseLeft]');

test('A heading is dragged to move its column, a line marking the drop and the rows keeping their sort; Esc puts it back; an answer read again leaves a drag under way alone', async () => {
  const { screen, onState, names, head, ghost, mark, again } = await viewAt('t=all&by=project&m=cost.sum&m=calls.count&m=turns.count');
  await expect.element(names).toHaveLength(3);
  expect(textsOf(names)).toEqual(['Cost', 'Calls', 'Pilot turns']);

  await dragOver(head('Pilot turns'), head('Cost'));
  await expect.element(ghost).toHaveTextContent('Pilot turns');
  await expect.element(mark).toBeVisible();
  await expect.element(head('Pilot turns')).toHaveClass('dragging');
  await again();
  await expect.element(screen.getByTestId('dashboard.row')).toHaveLength(4);
  expect(ghost.query()).toHaveTextContent('Pilot turns');
  expect(mark.query()).toBeVisible();
  expect(head('Pilot turns').query()).toHaveClass('dragging');
  expect(onState).not.toHaveBeenCalled();
  await letGo();

  await expect.poll(() => textsOf(names)).toEqual(['Pilot turns', 'Cost', 'Calls']);
  expect(ghost.query()).toBeNull();
  // The sort the rows had by default, their first measure's, is pinned to it, the entry in place.
  expect(onState.mock.calls).toEqual([['t=all&by=project&m=turns.count&m=cost.sum&m=calls.count&col=none&o=desc,cost.sum', true]]);

  await dragOver(head('Calls'), head('Pilot turns'));
  await expect.element(mark).toBeVisible();
  await userEvent.keyboard('{Escape}');
  expect(ghost.query()).toBeNull();
  expect(mark.query()).toBeNull();
  await letGo();

  expect(textsOf(names)).toEqual(['Pilot turns', 'Cost', 'Calls']);
  expect(onState).toHaveBeenCalledOnce();
});

test('A heading dragged as an answer is read again still finds its drop on the next move, the chart and its headings kept under the drag (V07)', async () => {
  const { screen, names, head, ghost, mark, again } = await viewAt('t=all&by=project&m=cost.sum&m=calls.count&m=turns.count');
  await expect.element(names).toHaveLength(3);
  await dragOver(head('Pilot turns'), head('Cost'));
  await expect.element(mark).toBeVisible();
  await again();
  await expect.element(screen.getByTestId('dashboard.row')).toHaveLength(4);

  await userEvent.pointer(movesOver(middle(head('Cost')), head('Calls')));

  expect(ghost.query()).toHaveTextContent('Pilot turns');
  expect(mark.query()).toBeVisible();
  await letGo();
  await expect.poll(() => textsOf(names)).toEqual(['Cost', 'Pilot turns', 'Calls']);
});

test('A heading dragged draws its name at the pointer and the drop’s line by hand as each move is handled, not in a render after it (F164.1)', async () => {
  const { names, head, ghost } = await viewAt('t=all&by=project&m=cost.sum&m=calls.count&m=turns.count');
  await expect.element(names).toHaveLength(3);
  const grip = boxOf(head('Pilot turns')).left;
  const from = middle(head('Pilot turns').getByTestId('dashboard.measure.sort'));
  const lifted = { x: from.x - 12, y: from.y };
  await userEvent.pointer([{ coords: from, keys: '[MouseLeft>]' }, ...moves(from, lifted, 3)]);
  expect(ghost.query()).toHaveTextContent('Pilot turns');

  // A listener added after the drag's own runs after it within each move, and reads what that move drew.
  const seen: { x: number; ghost: number; mark: boolean }[] = [];
  const read = ({ clientX }: PointerEvent) => seen.push({ x: clientX, ghost: boxOf(ghost).left, mark: document.querySelector('[data-testid="dashboard.drop-mark"]') !== null });
  window.addEventListener('pointermove', read);
  await userEvent.pointer(moves(lifted, { x: boxOf(head('Cost')).left + 2, y: from.y }, 8));
  window.removeEventListener('pointermove', read);

  expect(seen.length).toBeGreaterThan(1);
  for (const each of seen) expect(Math.abs(each.x - each.ghost - (from.x - grip))).toBeLessThan(1);
  expect(seen.at(-1)!.mark).toBe(true);
  await userEvent.keyboard('{Escape}');
  await letGo();
  expect(textsOf(names)).toEqual(['Cost', 'Calls', 'Pilot turns']);
});

test('In a table, a heading sorts, removes and moves its column and opens its panel, which the table’s scroll does not cut', async () => {
  const none = () => null;
  const { screen, onState, names, head, mark } = await viewAt('t=all&by=project&p=table&m=cost.sum&m=calls.count&m=turns.count', (props) => <HeadPanelBody {...props} stored={[]} threshold={none} form={none} />);
  await expect.element(names).toHaveLength(3);
  expect(textsOf(names)).toEqual(['Cost', 'Calls', 'Pilot turns']);
  const calls = head('Calls');
  await expect.element(calls.getByTestId('dashboard.measure.remove')).not.toBeVisible();

  await calls.getByTestId('dashboard.measure.sort').click();

  expect(onState.mock.lastCall).toEqual(['t=all&by=project&p=table&m=cost.sum&m=calls.count&m=turns.count&col=none&o=desc,calls.count', true]);
  await expect.element(calls.getByTestId('dashboard.measure.arrow')).toHaveTextContent('▼');

  await calls.hover();
  await calls.getByTestId('dashboard.measure.menu').click();
  const pane = screen.getByTestId('dashboard.measure-pane');
  await expect.element(pane).toBeInViewport({ ratio: 1 });
  expect(boxOf(pane).bottom).toBeGreaterThan(boxOf(screen.getByTestId('dashboard.table')).top + 60);
  await userEvent.keyboard('{Escape}');
  await expect.element(pane).not.toBeInTheDocument();

  await dragOver(head('Pilot turns'), head('Cost'));
  await expect.element(mark).toBeVisible();
  await letGo();
  await expect.poll(() => textsOf(names)).toEqual(['Pilot turns', 'Cost', 'Calls']);
  const all = screen.getByTestId('dashboard.table.all').getByTestId('dashboard.table.cell');
  await expect.element(all.first()).toHaveTextContent('5');
  await expect.element(all.nth(2)).toHaveTextContent('$2.29');

  await head('Pilot turns').hover();
  await head('Pilot turns').getByTestId('dashboard.measure.remove').click();
  await expect.poll(() => textsOf(names)).toEqual(['Cost', 'Calls']);
});
