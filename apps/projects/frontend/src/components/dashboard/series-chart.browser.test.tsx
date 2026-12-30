/**
 * A series as it is drawn on its answer (F163.3, F164.1, F164.2): a panel a measure over one axis, a
 * count's columns stacked by the color and any other measure's dots, joined by a line over time, the
 * running quota week hatched; an item's dot within its day; the band, the medians and the outliers'
 * rings, what the state's look leaves out, and with the columns off a sum's points; Relative in multiples
 * of the median; what a panel says of itself in the room its title leaves; and the lines over and under
 * the chart. Its plot is painted by hand into a node a render of the card leaves alone, anew at a new
 * width, down to 320 px, and stands in a page that is hidden. Where the marks stand and what is said of
 * them are series-layout.test.ts's and series-words.test.ts's.
 */

import { beforeEach, describe, expect, test, vi } from 'vitest';
import { page, userEvent } from 'vitest/browser';
import { HeadPanelBody } from '@/components/dashboard/measure-heads';
import type { Heads } from '@/hooks/use-measure-heads';
import { figure, multiple } from '@/lib/dashboard/figures';
import type { Series } from '@/lib/dashboard/series-layout';
import { readState, type ViewState } from '@/lib/dashboard/state';
import { boxOf, textsOf } from 'pilot-ui/testing/boxes';
import { stopClock } from 'pilot-ui/testing/clock';
import { hidePage, showPage } from 'pilot-ui/testing/hiding';
import { HeadedView, ViewOn } from '@/testing/dash';
import { colored, day, item, ordered, panel, point, quartiles, series, seriesAt, week } from '@/testing/dashboard-series';
import { useDrawerSlots } from '@/testing/drawer';
import { mount } from '@/testing/mount';
import { drawn, fills, panelOf } from '@/testing/plot';

const usd = (value: number | null) => figure('usd', value);

/** What a panel says of its measure, in dollars, beside its title: All and its median. */
const figures = (answer: Series, j: number) => `All ${usd(answer.all.values[j])} · median ${usd(answer.measures[j].median)} over ${answer.measures[j].over}`;

/** The time and the measures' names of a series' chart, its words and the lines around it. */
const partsOf = (screen: Awaited<ReturnType<typeof mount>>) => ({
  plot: screen.getByTestId('dashboard.series'),
  panels: screen.getByTestId('dashboard.series.panel'),
  headings: screen.getByTestId('dashboard.heads.measure'),
  names: screen.getByTestId('dashboard.series.name'),
  caption: screen.getByTestId('dashboard.series.caption'),
  said: screen.getByTestId('dashboard.series.said'),
  off: screen.getByTestId('dashboard.series.off'),
  cut: screen.getByTestId('dashboard.series.cut'),
  dotsCut: screen.getByTestId('dashboard.series.dots-cut'),
});

/** As many points in order, twenty minutes apart from 12 November. */
const inOrder = (count: number, more: (at: number) => Parameters<typeof ordered>[2] = () => ({})) =>
  Array.from({ length: count }, (_, at) => ordered(new Date(Date.UTC(2026, 10, 12, 10, 20 * at)).toISOString(), [], more(at)));

beforeEach(() => {
  // Half a week into the running one, the 47th.
  stopClock('2026-11-22T22:00:00Z');
});

describe('A view over time', () => {
  test('draws a panel a measure over the weeks it spans: a count’s columns stacked by the color, a ratio’s dots joined by a line, each on its own scale, the running week hatched', async () => {
    const state = readState('t=all&by=project&p=time,qweek&m=calls.count&m=r:overhead&col=source');
    // The third week has no ratio.
    const weeks = [
      week(-2, [], { split: [[2, 0, 0], null], color: 0 }),
      week(5, [], { split: [[2, 1, 0], null], color: 1 }),
      week(12, [], { split: [[5, 0, 3], null] }),
      week(19, [], { split: [[1, 3, 0], null], color: 1 }),
    ];
    const answer = seriesAt(state, weeks, { 'calls.count': [2, 3, 8, 4], 'r:overhead': [0.25, 0.5, null, 0.4] }, { color: colored(0, 0, 0) });
    const screen = await mount(<ViewOn state={state} answer={answer} />);
    const { panels, names, plot } = partsOf(screen);

    await expect.element(panels).toHaveLength(2);
    // The browser writes a day the American way: the month first.
    expect(textsOf(names)).toEqual(['Week of 10/29', 'Week 45 · 11/5', 'Week 46 · 11/12', 'Week 47 · 11/19']);

    const calls = panelOf(screen, 0);
    expect(textsOf(calls.scale)).toEqual(['0', '4', '8']);
    // A path a source, with a column in each week that holds Calls of it.
    expect(drawn(calls.columns)).toEqual([4, 2, 1]);
    expect(fills(calls.columns)).toEqual(['var(--series-0)', 'var(--series-1)', 'var(--series-2)']);
    expect(calls.dots.query()).toBeNull();

    const overhead = panelOf(screen, 1);
    expect(overhead.columns.query()).toBeNull();
    expect(overhead.line.elements()).toHaveLength(1);
    // A dot a week that has the ratio, in the hue of the source that cost the most in it.
    expect(drawn(overhead.dots)).toEqual([1, 2]);
    expect(fills(overhead.dots)).toEqual(['var(--series-0)', 'var(--series-1)']);

    await expect.element(screen.getByTestId('dashboard.series.running.words')).toMatchTextContent(/^Week .+ · 50% elapsed$/);
    const { left, width, right } = boxOf(plot);
    const hatched = boxOf(screen.getByTestId('dashboard.series.running'));
    // The last of the weeks, to the plot's right end.
    expect(hatched.width).toBeCloseTo((width - 92) / 4, 0);
    expect(hatched.right).toBeCloseTo(right - 18, 0);
    expect(hatched.left).toBeGreaterThan(left);
  });

  test('says what lies off its axis, and of a scope with nothing in it that there is nothing, its headings kept', async () => {
    const sessions = readState('t=all&by=psession&p=order&m=calls.count&col=none');
    const [first] = inOrder(1);
    const screen = await mount(
      <ViewOn state={sessions} answer={seriesAt(sessions, [first], { 'calls.count': [13] }, { off_axis: { ...point(null, [1234]), label: '(No Pilot session)' } })} />,
    );
    const { plot, off, headings } = partsOf(screen);
    await expect.element(off).toHaveTextContent('Off the axis: (No Pilot session), 1,234');
    await expect.element(plot).toBeVisible();

    const nothing = readState('t=all&by=project&p=time,day&m=cost.sum&m=calls.count&col=none');
    await screen.rerender(<ViewOn state={nothing} answer={seriesAt(nothing, [], {})} />);

    await expect.element(screen.getByTestId('dashboard.empty')).toHaveTextContent('Nothing in this scope');
    expect(textsOf(headings)).toEqual(['Cost', 'Calls']);
    expect(plot.query()).toBeNull();
    expect(off.query()).toBeNull();
  });
});

test('A view in order has a point an item along it with no line, and past the points answered a line saying how many there are', async () => {
  const state = readState('t=all&by=pturn&p=order&m=cost.sum&m=cost.median&col=none');
  const costs = [0.41, 0.2, 0.25, 0.32, 0.11];
  const answer = seriesAt(state, inOrder(5), { 'cost.sum': costs, 'cost.median': costs });
  const screen = await mount(<ViewOn state={state} answer={answer} />);
  const { panels, names, caption, cut } = partsOf(screen);

  await expect.element(panels).toHaveLength(2);
  await expect.element(caption).toHaveTextContent('Pilot turn, in the order sent →');
  expect(drawn(panelOf(screen, 0).columns)).toEqual([5]);
  expect(drawn(panelOf(screen, 1).dots)).toEqual([5]);
  expect(panelOf(screen, 1).line.query()).toBeNull();
  await expect.element(names.first()).toHaveTextContent('11/12');
  expect(cut.query()).toBeNull();

  const one = readState('t=all&by=pturn&p=order&m=cost.sum&col=none');
  await screen.rerender(<ViewOn state={one} answer={seriesAt(one, inOrder(3), { 'cost.sum': costs.slice(2) }, { total_points: 5 })} />);

  await expect.element(cut).toHaveTextContent('The latest 3 of 5 points');
  expect(drawn(panelOf(screen, 0).columns)).toEqual([3]);
});

describe('What a series draws', () => {
  test('is the band from the first item it is full at, the median, and the outliers ringed, past 200 dots in view theirs alone, each said beside the title; what is picked in their place is drawn', async () => {
    const written = 't=all&by=pturn&p=order&m=cost.sum&m=cost.median&col=none';
    const costs = Array.from({ length: 204 }, (_, at) => (at % 50 === 20 ? 3 : 1 + (at % 5) / 10));
    // The first fifteen have too few before them.
    const band = costs.map((_, at) => (at < 15 ? null : quartiles([1, 1.2, 1.3])));
    const more = { median: 1.2, over: '204 ended Pilot turns', band, outliers: [20, 70, 120, 170] };
    const answer = series(
      'turn_seq',
      [panel('cost.sum', { ...more, label: 'Cost' }), panel('cost.median', { ...more, label: 'Cost (median)', aggregate: 'median', kind: 'point', outliers: [20, 70, 120] })],
      inOrder(204).map((at, index) => ({ ...at, values: [costs[index], costs[index]] })),
      { address: `#dash/${written}`, all: { ...point(null, [251.2, 1.2]) } },
    );
    const view = (look: string) => <ViewOn state={readState(`${written}${look}`)} answer={answer} />;
    const screen = await mount(view(''));
    const { panels, said, plot } = partsOf(screen);

    await expect.element(panels).toHaveLength(2);
    const [cost, median] = [panelOf(screen, 0), panelOf(screen, 1)];
    expect([drawn(cost.columns), drawn(cost.rings)]).toEqual([[204], [4]]);
    expect([drawn(median.dots), drawn(median.rings)]).toEqual([[3], [3]]);
    expect([textsOf(cost.medianName), textsOf(median.medianName)]).toEqual([['median'], ['median']]);
    const words = 'band: rolling median and IQR of the previous 10 Pilot turns, from the 16th on';
    expect(textsOf(said)).toEqual([`${figures(answer, 0)} · ${words}`, `${figures(answer, 1)} · 204 Pilot turns, the outliers alone as dots · ${words}`]);
    // Both begin at the sixteenth of the points.
    for (const part of [cost.band, cost.rolling]) expect((part.element() as SVGPathElement).getBBox().x).toBeCloseTo(74 + (15.5 * (boxOf(plot).width - 92)) / 204, 1);

    await screen.rerender(view('&dw=dots:all'));

    expect(drawn(median.dots)).toEqual([204]);
    expect(drawn(median.rings)).toEqual([3]);
    expect(textsOf(said)[1]).toBe(`${figures(answer, 1)} · ${words}`);

    await screen.rerender(view('&dw=dots:none,med:off,band:off'));

    expect(median.dots.query()).toBeNull();
    for (const { rings, band: area, rolling, median: dashed, medianName } of [cost, median]) for (const part of [rings, area, rolling, dashed, medianName]) expect(part.query()).toBeNull();
    expect(textsOf(said)[0]).toBe(figures(answer, 0));
    expect(drawn(cost.columns)).toEqual([204]);
  });

  test('is a dot an item within its day, and past the dots answered a line saying how many there are, the band reading those left out', async () => {
    const [over, look] = ['t=all&by=project&p=time,day', '&col=none&dw=dots:all'];
    const days = Array.from({ length: 21 }, (_, at) => day(at + 1, [10, 10]));
    // Ten turns a day: the band begins in the second day.
    const items = (count: number, before = 0) => ({
      kind: 'items' as const,
      aggregate: 'median' as const,
      grain: 'pturn',
      label: 'Cost per Pilot turn (median)',
      median: 1.2,
      over: '210 ended Pilot turns',
      dots: Array.from({ length: count }, (_, at) => item(21 - Math.ceil((count - at) / 10), 1 + (at % 7) / 10, { key: `turn-${at}` })),
      total_dots: 210,
      band: Array.from({ length: count }, (_, at) => (at + before < 15 ? null : quartiles([1, 1.2, 1.3]))),
      before,
    });
    const whole = series('day', [panel('cost.median.pturn', items(210)), panel('calls.count', { label: 'Calls', aggregate: 'count', format: 'count' })], days, {
      address: `#dash/${over}&m=cost.median.pturn&m=calls.count&col=none`,
    });
    const screen = await mount(<ViewOn state={readState(`${over}&m=cost.median.pturn&m=calls.count${look}`)} answer={whole} />);
    const { panels, said, dotsCut } = partsOf(screen);

    await expect.element(panels).toHaveLength(2);
    const [turns, calls] = [panelOf(screen, 0), panelOf(screen, 1)];
    expect(drawn(turns.dots)).toEqual([210]);
    expect(turns.line.query()).toBeNull();
    // It breaks between two days.
    expect(drawn(turns.rolling)).toEqual([20]);
    // Over time the points themselves have none.
    expect(calls.band.query()).toBeNull();
    expect(textsOf(said)[0]).toBe(`${figures(whole, 0)} · 210 Pilot turns as dots · band: rolling median and IQR of the previous 10 Pilot turns, from the 16th on`);
    expect(dotsCut.query()).toBeNull();

    const latest = series('day', [panel('cost.median.pturn', items(25, 15))], days, { address: `#dash/${over}&m=cost.median.pturn&col=none` });
    await screen.rerender(<ViewOn state={readState(`${over}&m=cost.median.pturn${look}`)} answer={latest} />);

    await expect.element(dotsCut).toHaveTextContent('The latest 25 of 210 dots of Cost per Pilot turn (median)');
    expect(drawn(turns.dots)).toEqual([25]);
    expect(textsOf(said)).toEqual([
      `${figures(latest, 0)} · 25 Pilot turns as dots · band: rolling median and IQR of the previous 10 Pilot turns, warmed up on 15 before the first drawn, from the first on`,
    ]);
  });

  test('is with the columns off a sum’s point a bucket in its color, joined over time; Relative reads each panel in multiples of its median, its line 1×', async () => {
    const written = 't=all&by=project&p=time,day&m=cost.sum&m=calls.count&col=source';
    const costs = [1.5, 4, 2.5, 3];
    const days = costs.map((cost, at) => day(at + 9, [cost, 3], { split: [at === 1 ? [1, 3] : [cost - 0.5, 0.5], [2, 1]], color: at === 1 ? 1 : 0 }));
    const answer = series(
      'day',
      [panel('cost.sum', { label: 'Cost', stacks: true, median: 2, over: '4 days' }), panel('calls.count', { label: 'Calls', aggregate: 'count', format: 'count', stacks: true, median: 3, over: '4 days' })],
      days,
      { address: `#dash/${written}`, color: colored(0, 0) },
    );
    const view = (look: string) => <ViewOn state={readState(`${written}${look}`)} answer={answer} />;
    const screen = await mount(view(''));
    const { plot, said } = partsOf(screen);
    await expect.element(plot).toBeVisible();
    const cost = panelOf(screen, 0);
    expect(drawn(cost.columns)).toEqual([4, 4]);
    expect(cost.line.query()).toBeNull();

    await screen.rerender(view('&dw=cols:off'));

    expect(cost.line.elements()).toHaveLength(1);
    expect(cost.columns.query()).toBeNull();
    // A dot a day, three in the first source's hue and one in the second's.
    expect(drawn(cost.dots)).toEqual([3, 1]);
    expect(textsOf(cost.scale)).toEqual(['0', usd(2), usd(4)]);
    const line = cost.line.element().getAttribute('d');

    await screen.rerender(view('&dw=cols:off&rel=1'));

    expect(textsOf(cost.medianName)).toEqual(['1×']);
    expect(textsOf(cost.scale)).toEqual(['0', multiple(1), multiple(2)]);
    expect(cost.line.element().getAttribute('d')).toBe(line);
    // What it says of itself is in the measure's own figures.
    expect(textsOf(said)[0]).toBe(figures(answer, 0));
  });

  test('is said beside its title in the room the title leaves, whole in its tooltip', async () => {
    const written = 't=all&by=pturn&p=order&m=cost.sum&col=none';
    const answer = series('turn_seq', [panel('cost.sum', { label: 'Cost', median: 0.25, over: '4 ended Pilot turns', band: Array<null>(5).fill(null) })], inOrder(5).map((at) => ({ ...at, values: [0.25] })), {
      address: `#dash/${written}`,
    });
    const screen = await mount(<ViewOn state={readState(written)} answer={answer} />);
    const { plot, headings, said } = partsOf(screen);
    await expect.element(said).toMatchTextContent(/ · band withheld: 5 Pilot turns, drawn from the 16th on$/);

    (screen.getByTestId('dashboard.main').element() as HTMLElement).style.maxWidth = '400px';
    await expect.poll(() => boxOf(plot).width).toBeLessThan(400);

    const [chart, title, words] = [boxOf(plot), boxOf(screen.getByTestId('dashboard.measure')), boxOf(said)];
    expect(words.left).toBeGreaterThanOrEqual(title.right);
    expect(words.right).toBeLessThanOrEqual(chart.right - 18 + 0.5);
    expect(said.element().scrollWidth).toBeGreaterThan(said.element().clientWidth);
    // The title keeps its room, its name uncut.
    expect(headings.element().scrollWidth).toBeLessThanOrEqual(headings.element().clientWidth);
    expect(said.element().getAttribute('title')).toBe(said.element().textContent);
  });
});

/** The panel of a heading as the app draws it, with nothing it would open. */
const none = () => null;
const Panel: Heads['panel'] = (props) => <HeadPanelBody {...props} stored={[]} threshold={none} form={none} />;

test('The plot is painted by hand into a node the page leaves alone: a render of the card touches none of it, a new width paints it anew, down to 320 px', async () => {
  const turns = inOrder(5);
  const costs = [0.41, 0.2, 0.25, 0.32, 0.11];
  const answer = (state: ViewState) => seriesAt(state, turns, { 'cost.sum': costs, 'calls.count': [4, 3, 3, 2, 1] });
  /** The view, the drawer beside it once it is `open`. */
  function Beside({ open }: { open: boolean }) {
    return <HeadedView from="t=all&by=pturn&p=order&m=cost.sum&m=calls.count&col=none" answer={answer} panel={Panel} {...useDrawerSlots(open ? <p>The items</p> : null)} />;
  }
  const screen = await mount(<Beside open={false} />);
  const { plot, panels } = partsOf(screen);
  await expect.element(panels).toHaveLength(2);
  const nodes = () => [...plot.element().querySelectorAll('*')];
  const kept = () => nodes().filter((node) => node.classList.contains('kept')).length;
  nodes().forEach((node) => node.classList.add('kept'));
  const all = kept();
  expect(all).toBeGreaterThan(20);

  // The heading's panel opened: the card renders.
  const cost = screen.getByTestId('dashboard.measure').filter({ has: page.getByText('Cost', { exact: true }) });
  await cost.hover();
  await cost.getByTestId('dashboard.measure.menu').click();
  await expect.element(screen.getByTestId('dashboard.measure-pane')).toBeVisible();
  expect([kept(), nodes().length]).toEqual([all, all]);
  await screen.getByTestId('dashboard.measure-pane.close').click();

  // The main area narrowed by the drawer beside it: the chart at the width it is left.
  const wide = boxOf(plot).width;
  await screen.rerender(<Beside open />);
  await expect.poll(() => boxOf(plot).width).toBeLessThan(700);
  expect(kept()).toBeLessThan(nodes().length);
  const [card, narrow] = [boxOf(screen.getByTestId('dashboard.card')), boxOf(plot)];
  expect(narrow.width).toBeLessThan(wide);
  expect(card.right - narrow.right).toBeCloseTo(narrow.left - card.left, 0);

  (screen.getByTestId('dashboard.main').element() as HTMLElement).style.maxWidth = '300px';
  await expect.poll(() => boxOf(plot).width).toBe(320);
  expect(drawn(panelOf(screen, 0).columns)).toEqual([5]);
});

test('A series that the next one is on its way for leads nowhere: its panel says nothing of a click, and a click does nothing', async () => {
  const state = readState('t=all&by=project&p=time,qweek&m=calls.count&col=none');
  const onState = vi.fn();
  const screen = await mount(<ViewOn state={state} answer={seriesAt(state, [week(19, [])], { 'calls.count': [16] })} drills={{ rows: undefined, series: undefined }} onState={onState} />);
  const surface = screen.getByTestId('dashboard.series.surface');
  const tip = screen.getByTestId('dashboard.tip');
  await expect.element(surface).toBeVisible();
  const { left, bottom, width } = boxOf(surface);
  const spot = { x: left + width / 2, y: bottom - 10 };

  await userEvent.pointer({ coords: spot });
  await expect.element(tip).toBeVisible();
  await expect.element(tip).toMatchTextContent('16');
  await expect.element(tip).not.toMatchTextContent('A click');
  await userEvent.pointer({ coords: spot, keys: '[MouseLeft]' });

  expect(onState).not.toHaveBeenCalled();
});

test('In a page hidden and shown again the chart is the same one, its plot not painted anew, but at the width another window gives it', async () => {
  const state = readState('t=all&by=project&p=time,qweek&m=calls.count&col=none');
  const screen = await mount(<ViewOn state={state} answer={seriesAt(state, [week(12, []), week(19, [])], { 'calls.count': [16, 9] })} />);
  const { plot, panels } = partsOf(screen);
  await expect.element(panels).toBeVisible();
  const [stood, painted, was] = [plot.element(), panels.element(), boxOf(plot).width];

  await hidePage();
  expect([plot.element(), panels.element()]).toEqual([stood, painted]);
  await showPage();
  expect([plot.element() === stood, panels.element() === painted]).toEqual([true, true]);
  expect(boxOf(plot).width).toBe(was);

  await hidePage();
  await page.viewport(1000, 720);
  await showPage();
  await expect.poll(() => boxOf(plot).width).toBe(was - 280);
  expect(plot.element() === stood).toBe(true);
});
