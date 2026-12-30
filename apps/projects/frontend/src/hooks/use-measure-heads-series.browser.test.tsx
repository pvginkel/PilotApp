/**
 * A panel's title is its measure's heading (F163.4): in a series it sorts nothing, its menu and its ×
 * change the measure, and it is dragged down the chart, its name at the pointer and a line across the plot
 * marking the drop, between two panels, at a larger UI size too; Esc puts it back. A column's heading is
 * use-measure-heads.browser.test.tsx's, and what a move makes of the measures measures.test.ts's.
 */

import { beforeEach, expect, test, vi } from 'vitest';
import { page, userEvent, type Locator } from 'vitest/browser';
import { HeadPanelBody } from '@/components/dashboard/measure-heads';
import type { Heads } from '@/hooks/use-measure-heads';
import type { Words } from '@/lib/dashboard/describe';
import type { ViewState } from '@/lib/dashboard/state';
import { boxOf, textsOf } from 'pilot-ui/testing/boxes';
import { HeadedView } from '@/testing/dash';
import { figure, MEASURES } from '@/testing/dashboard';
import { ordered, seriesAt, WORDS } from '@/testing/dashboard-series';
import { mount } from '@/testing/mount';
import { drawn, panelOf } from '@/testing/plot';
import { pickSize } from '@/testing/size';

const TOKENS: Words = { ...WORDS, measures: { ...MEASURES, figures: [...MEASURES.figures!, { ...figure('tokens', 'Tokens', 'call'), format: 'tokens' }] } };

const TURNS = Array.from({ length: 5 }, (_, at) => ordered(new Date(Date.UTC(2026, 10, 12, 10, 20 * at)).toISOString(), []));
const COSTS = [0.41, 0.2, 0.25, 0.32, 0.11];
const FIGURES = { 'cost.sum': COSTS, 'calls.count': [4, 3, 3, 2, 1], 'tokens.sum': [900, 700, 400, 300, 100], 'tokens.median': [90, 70, 40, 30, 10] };
const answer = (state: ViewState) => seriesAt(state, TURNS, FIGURES);

const FROM = 't=all&by=pturn&p=order&m=cost.sum&m=calls.count&m=tokens.sum&col=none';

const none = () => null;
const Panel: Heads['panel'] = (props) => <HeadPanelBody {...props} stored={[]} threshold={none} form={none} />;

/** Three panels in order, Cost, Calls and Tokens, and what a test reads and does of their headings. */
async function threePanels() {
  const onState = vi.fn<(state: string, replace: boolean) => void>();
  const screen = await mount(<HeadedView from={FROM} words={TOKENS} answer={answer} onState={onState} panel={Panel} />);
  const names = screen.getByTestId('dashboard.heads.measure');
  await expect.element(names).toHaveLength(3);
  expect(textsOf(names)).toEqual(['Cost', 'Calls', 'Tokens']);
  const measure = (name: string) => {
    const head = screen.getByTestId('dashboard.measure').filter({ has: page.getByText(name, { exact: true }) });
    return { head, sort: head.getByTestId('dashboard.measure.sort'), arrow: head.getByTestId('dashboard.measure.arrow'), menu: head.getByTestId('dashboard.measure.menu'), remove: head.getByTestId('dashboard.measure.remove') };
  };
  return { screen, onState, names, measure, plot: screen.getByTestId('dashboard.series'), ghost: screen.getByTestId('dashboard.drag-ghost'), mark: screen.getByTestId('dashboard.drop-mark') };
}

interface Spot {
  x: number;
  y: number;
}

/** Where a heading is gripped: its name's start. */
const gripOf = (head: Locator): Spot => ({ x: boxOf(head).left + 8, y: boxOf(head).top + 10 });

const moves = (from: Spot, to: Spot, steps: number) => Array.from({ length: steps }, (_, step) => ({ coords: { x: from.x + ((to.x - from.x) * (step + 1)) / steps, y: from.y + ((to.y - from.y) * (step + 1)) / steps } }));

/** A press at `from`, moved over `to`, the button held. */
const lift = (from: Spot, ...to: Spot[]) => userEvent.pointer([{ coords: from }, { coords: from, keys: '[MouseLeft>]' }, ...to.flatMap((spot, index) => moves(index === 0 ? from : to[index - 1], spot, 5))]);

const letGo = () => userEvent.pointer('[/MouseLeft]');

beforeEach(async () => {
  // A window that holds the three panels whole.
  await page.viewport(1280, 1100);
});

test('A panel’s title is its measure’s heading, which sorts nothing: its menu and its × change the measure, and it is dragged down the chart, a line across the plot marking the drop', async () => {
  const { screen, onState, names, measure, plot, ghost, mark } = await threePanels();
  const [cost, tokens] = [measure('Cost'), measure('Tokens')];
  expect(tokens.sort.query()).toBeNull();
  expect(tokens.arrow.query()).toBeNull();
  await expect.element(tokens.menu).not.toBeVisible();
  await tokens.head.hover();
  await expect.element(tokens.menu).toBeVisible();

  // Lifted and moved over the first panel's upper half.
  const grip = gripOf(tokens.head);
  const first = boxOf(cost.head);
  const over = { x: first.left + 8, y: first.top + 12 };
  await lift(grip, { x: grip.x + 6, y: grip.y - 14 }, over);
  await expect.element(ghost).toHaveTextContent('Tokens');
  const [line, chart] = [boxOf(mark), boxOf(plot)];
  // Across the plot, over the first panel's heading.
  expect([line.left, line.width].map(Math.round)).toEqual([chart.left + 74, chart.width - 92].map(Math.round));
  expect(line.height).toBe(2);
  expect(line.top).toBeLessThan(first.top);
  expect(line.top).toBeGreaterThan(first.top - 24);
  await userEvent.keyboard('{Escape}');
  expect(mark.query()).toBeNull();
  await letGo();
  expect(textsOf(names)).toEqual(['Cost', 'Calls', 'Tokens']);
  expect(onState).not.toHaveBeenCalled();

  await lift(grip, over);
  await expect.element(mark).toBeVisible();
  await letGo();

  await expect.poll(() => textsOf(names)).toEqual(['Tokens', 'Cost', 'Calls']);
  const by = 't=all&by=pturn&p=order';
  expect(onState.mock.calls).toEqual([[`${by}&m=tokens.sum&m=cost.sum&m=calls.count&col=none`, true]]);

  await cost.head.hover();
  await cost.remove.click();
  await expect.poll(() => textsOf(names)).toEqual(['Tokens', 'Calls']);
  await tokens.head.hover();
  await tokens.menu.click();
  await screen.getByTestId('dashboard.measure-pane.aggregate.median').click();
  await expect.poll(() => textsOf(names)).toEqual(['Tokens (median)', 'Calls']);
  await expect.element(screen.getByTestId('dashboard.measure-pane')).toBeVisible();
  expect(panelOf(screen, 0).columns.query()).toBeNull();
  expect(drawn(panelOf(screen, 0).dots)).toEqual([5]);
  // Each in place of the entry.
  expect(onState.mock.calls.slice(1)).toEqual([
    [`${by}&m=tokens.sum&m=calls.count&col=none`, true],
    [`${by}&m=tokens.median&m=calls.count&col=none`, true],
  ]);
});

test('A panel’s title dragged at a larger UI size has its name at the pointer and its line between the panels', async () => {
  pickSize(4);
  const { names, measure, ghost, mark } = await threePanels();
  const grip = gripOf(measure('Cost').head);
  const last = boxOf(measure('Tokens').head);
  // Past the second panel's middle, short of the third's heading.
  const to = { x: grip.x + 32, y: last.top - 30 };

  await lift(grip, to);

  const name = boxOf(ghost);
  expect(Math.abs(name.left - (to.x - 8))).toBeLessThan(1);
  expect(Math.abs(name.top - (to.y - 10))).toBeLessThan(1);
  expect(Math.abs(last.top - boxOf(mark).top - 9)).toBeLessThan(4);
  await letGo();
  await expect.poll(() => textsOf(names)).toEqual(['Calls', 'Cost', 'Tokens']);
});
