/** A measure's heading's panel (measure-heads.tsx; F163.4): the aggregates and the grains its figure takes, one picked changing the measure in place with the panel left open and the sort following its column; and where it stands once a page that is hidden is shown again. The rules are measures.test.ts's and sorts.test.ts's. */

import { expect, test, vi } from 'vitest';
import { page, userEvent, type Locator } from 'vitest/browser';
import { HeadPanelBody } from '@/components/dashboard/measure-heads';
import type { Heads } from '@/hooks/use-measure-heads';
import type { Words } from '@/lib/dashboard/describe';
import type { ViewState } from '@/lib/dashboard/state';
import { boxOf, textsOf } from 'pilot-ui/testing/boxes';
import { hidePage, showPage } from 'pilot-ui/testing/hiding';
import { HeadedView } from '@/testing/dash';
import { answerAt, MEASURES, WORDS } from '@/testing/dashboard';
import { mount } from '@/testing/mount';

const AGGREGATES = ['Sum', 'Median', 'Mean', 'Max', 'P90', 'Count'].map((label) => ({ key: label.toLowerCase(), label, line: '' }));
const ALL: Words = { ...WORDS, measures: { ...MEASURES, aggregates: AGGREGATES } };

const none = () => null;
const Panel: Heads['panel'] = (props) => <HeadPanelBody {...props} stored={[]} threshold={none} form={none} />;

const FIGURES = Object.fromEntries(['Bikes', 'Recipes'].map((name) => [name, { 'cost.sum': 1, 'cost.median': 1, 'cost.median.conversation': 1, 'calls.count': 3 }]));

test('holds the aggregate and the grain, stays open over a change, the sort following its column, and closes by Esc', async () => {
  const onState = vi.fn<(state: string, replace: boolean) => void>();
  const screen = await mount(<HeadedView from="t=all&by=project&m=cost.sum&m=calls.count&o=asc,cost.sum" words={ALL} answer={(state) => answerAt(state, FIGURES)} onState={onState} panel={Panel} />);
  const names = screen.getByTestId('dashboard.heads.measure');
  const pane = screen.getByTestId('dashboard.measure-pane');
  const name = pane.getByTestId('dashboard.measure-pane.name');
  const choices = (of: string): Locator => pane.getByRole('group', { name: of }).getByRole('button');
  const choice = (of: string, key: string) => pane.getByTestId(`dashboard.measure-pane.${of}.${key}`);
  const open = async (measure: string) => {
    const head = screen.getByTestId('dashboard.measure').filter({ has: page.getByText(measure, { exact: true }) });
    await head.hover();
    await head.getByTestId('dashboard.measure.menu').click();
  };
  await expect.element(names).toHaveLength(2);
  expect(textsOf(names)).toEqual(['Cost', 'Calls']);

  await open('Calls');
  await expect.element(name).toHaveTextContent('Calls');
  expect(textsOf(choices('Aggregate'))).toEqual(['Sum', 'Median', 'Mean', 'Max', 'P90', 'Count']);
  await pane.getByTestId('dashboard.measure-pane.close').click();
  await expect.element(pane).not.toBeInTheDocument();

  await open('Cost');
  await expect.element(name).toHaveTextContent('Cost');
  expect(textsOf(choices('Aggregate'))).toEqual(['Sum', 'Median', 'Mean', 'Max', 'P90']);
  await expect.element(choice('aggregate', 'sum')).toHaveAttribute('aria-pressed', 'true');
  await expect.element(choices('Grain').first()).toHaveTextContent('Call');
  await expect.element(choice('grain', 'call')).toHaveAttribute('aria-pressed', 'true');

  await choice('aggregate', 'median').click();

  await expect.poll(() => textsOf(names)).toEqual(['Cost (median)', 'Calls']);
  await expect.element(name).toHaveTextContent('Cost (median)');
  await expect.element(choice('aggregate', 'median')).toHaveAttribute('aria-pressed', 'true');

  await choice('grain', 'conversation').click();

  await expect.poll(() => textsOf(names)).toEqual(['Cost per conversation (median)', 'Calls']);
  await expect.element(pane).toBeVisible();
  // Each in place of the entry.
  expect(onState.mock.calls).toEqual([
    ['t=all&by=project&m=cost.median&m=calls.count&col=none&o=asc,cost.median', true],
    ['t=all&by=project&m=cost.median.conversation&m=calls.count&col=none&o=asc,cost.median.conversation', true],
  ]);

  await userEvent.keyboard('{Escape}');
  await expect.element(pane).not.toBeInTheDocument();
});

test('stands under its heading in a page hidden and shown again, a line come over that meanwhile and the window another', async () => {
  const answer = (state: ViewState) => answerAt(state, FIGURES);
  /** The view under the lines of its scope, `lines` of them. */
  const drawn = (lines: number) => <HeadedView from="t=all&by=project&m=cost.sum&m=calls.count" words={ALL} answer={answer} panel={Panel} scope={<div style={{ height: lines * 34 }} />} />;
  const screen = await mount(drawn(1));
  const head = screen.getByTestId('dashboard.measure').last();
  await head.hover();
  await head.getByTestId('dashboard.measure.menu').click();
  const pane = screen.getByTestId('dashboard.measure-pane');
  await expect.element(pane).toBeVisible();
  /** How far the panel stands from its heading's left, and under its foot. */
  const from = () => ({ across: boxOf(pane).left - boxOf(head).left, under: boxOf(pane).top - boxOf(head).bottom });
  const under = { across: expect.closeTo(0, 0), under: expect.closeTo(6, 0) };
  expect(from()).toEqual(under);
  const stood = boxOf(head);

  await hidePage();
  await screen.rerender(drawn(2));
  await showPage();
  expect(boxOf(head).top).toBe(stood.top + 34);
  expect(from()).toEqual(under);

  await hidePage();
  await page.viewport(1000, 720);
  await showPage();
  await expect.poll(() => boxOf(pane).left).toBeLessThan(stood.left);
  await expect.poll(from).toEqual(under);
});
