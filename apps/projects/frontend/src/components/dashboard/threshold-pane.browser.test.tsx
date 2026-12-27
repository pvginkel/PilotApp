/**
 * A measure's threshold as it is made and changed (threshold-pane.tsx; F162.5): in the place of the
 * panel of the heading it is made from, its arrow the way back, on a ratio the By's rows alone, its
 * number asked first; on each item, Is or Is not, with a quick filter to keep it as, neither of which
 * the By's rows have. What a threshold keeps is the server's, and that its chip joins the scope and
 * its quick filter everyone's is thresholds.spec.ts's and quick-filters.spec.ts's.
 */

import type { ComponentProps } from 'react';
import { expect, test, vi } from 'vitest';
import { userEvent } from 'vitest/browser';
import { HeadPanelBody } from '@/components/dashboard/measure-heads';
import { ThresholdPaneBody, type ThresholdPaneProps } from '@/components/dashboard/threshold-pane';
import { HeadedView } from '@/testing/dash';
import { answerAt } from '@/testing/dashboard';
import { mount } from '@/testing/mount';
import { nameFieldOf, scopeOf, thresholdIn } from '@/testing/scope';

const Name = nameFieldOf(() => undefined);
const Threshold = (pane: ThresholdPaneProps) => <ThresholdPaneBody {...pane} nameField={Name} />;
const Form = () => null;
const Panel = (panel: Omit<ComponentProps<typeof HeadPanelBody>, 'stored' | 'threshold' | 'form'>) => <HeadPanelBody {...panel} stored={[]} threshold={Threshold} form={Form} />;

/** A view by project of the measures `written`, the panel of the heading at `at` opened, and what the view moved to. */
async function panelOf(written: string, at: number) {
  const moves = vi.fn<(state: string) => void>();
  const figures = { Bikes: { 'cost.sum': 1.18, 'r:per_call': 0.39 }, Recipes: { 'cost.sum': 1.11, 'r:per_call': 0.09 } };
  const screen = await mount(<HeadedView from={`t=all&by=project&${written}&col=none`} answer={(state) => answerAt(state, figures)} panel={Panel} onState={moves} />);
  const heading = screen.getByTestId('dashboard.measure').nth(at);
  await heading.hover();
  await heading.getByTestId('dashboard.measure.menu').click();
  const root = screen.getByTestId('dashboard.threshold');
  return { moves, panel: { root: screen.getByTestId('dashboard.measure-pane'), name: screen.getByTestId('dashboard.measure-pane.name'), filter: screen.getByTestId('dashboard.measure-pane.filter') }, threshold: { root, ...thresholdIn(root) } };
}

test('on a ratio, by Filter… in its heading’s panel, is on the By’s rows alone and waits for a number; its arrow goes back to the panel', async () => {
  const { panel, threshold } = await panelOf('m=cost.sum&m=r:per_call', 1);
  await panel.filter.click();

  await expect.element(threshold.name).toHaveTextContent('Filter by Cost per call');
  await expect.element(threshold.rowsAlone).toBeVisible();
  await expect.element(threshold.items).not.toBeInTheDocument();
  await expect.element(threshold.quickFilter).not.toBeInTheDocument();
  await expect.element(threshold.number).toHaveFocus();
  await expect.element(threshold.apply).toBeDisabled();

  await threshold.back.click();
  await expect.element(panel.name).toHaveTextContent('Cost per call');
  await expect.element(threshold.root).not.toBeInTheDocument();
});

test('on the By’s rows has no Is not and no quick filter, on each item both', async () => {
  const { moves, panel, threshold } = await panelOf('m=cost.sum', 0);
  await panel.filter.click();

  await expect.element(threshold.rows).toHaveAttribute('aria-pressed', 'true');
  await expect.element(threshold.quickFilter).not.toBeInTheDocument();
  await expect.element(threshold.isNot).not.toBeInTheDocument();
  await threshold.items.click();
  await expect.element(threshold.items).toHaveTextContent('Each call');
  await expect.element(threshold.isNot).toBeVisible();
  await threshold.number.fill('1');
  await threshold.apply.click();

  expect(moves.mock.calls.map(([state]) => state)).toEqual(['t=all&by=project&m=cost.sum&c=@items,gt,1,cost.sum&col=none']);
});

test('on each item is changed by its chip’s words, Is or Is not, and makes a quick filter of what the pane has, under a name, with no move of the view’s', async () => {
  const { chip, threshold, name, moves, made } = await scopeOf('t=all&by=project&m=cost.sum&c=@items,gt,1,cost.sum&col=none');
  const { words } = chip(0);
  await expect.element(words).toHaveTextContent('Each call: Cost > 1');

  await words.click();
  await expect.element(threshold.items).toHaveAttribute('aria-pressed', 'true');
  await expect.element(threshold.back).not.toBeInTheDocument();
  await threshold.isNot.click();
  await threshold.apply.click();

  await expect.element(words).toHaveTextContent('Each call not: Cost > 1');
  expect(moves).toEqual(['t=all&by=project&m=cost.sum&c=!@items,gt,1,cost.sum&col=none']);

  await words.click();
  await threshold.quickFilter.click();
  await expect.element(name.field).toHaveValue('Each call not: Cost > 1');
  await expect.element(name.field).toHaveFocus();
  await name.field.fill('Cheap calls');
  await name.save.click();

  expect(made.mock.calls).toEqual([[{ label: 'Cheap calls', chip: '!@items,gt,1,cost.sum' }]]);
  await expect.element(threshold.root).not.toBeInTheDocument();
  expect(moves).toHaveLength(1);

  await words.click();
  await threshold.rows.click();
  await expect.element(threshold.quickFilter).not.toBeInTheDocument();
  await expect.element(threshold.isNot).not.toBeInTheDocument();
  await userEvent.keyboard('{Escape}');
  await expect.element(threshold.root).not.toBeInTheDocument();
});
