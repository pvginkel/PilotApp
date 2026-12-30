/**
 * The view's card's head as it is drawn (card-head.tsx; F163.1 to F163.3, F163.7), what it offers and
 * what a pick makes of the view head.test.ts's: its line, By and the presentation, at the right
 * + Measure, Color, Relative, Options and Items; the presentations a By offers, and over time the grains,
 * By dimmed; By's list, "n hidden" and its unfolding, its search
 * and Esc in it, and a dimension's star; Color's; Relative, which reads the chart's figures otherwise
 * and is greyed over a table; and the table's Copy and CSV, whose text is table.test.ts's.
 */

import { useState } from 'react';
import { describe, expect, test, vi } from 'vitest';
import { userEvent } from 'vitest/browser';
import { AddMeasureBody } from '@/components/dashboard/measure-heads';
import { ByList, CardHeadFrame, ColorList } from '@/components/dashboard/card-head';
import type { Words } from '@/lib/dashboard/describe';
import type { Rows } from '@/lib/dashboard/rows-layout';
import { isSeries, readState, writeState, type ViewState } from '@/lib/dashboard/state';
import { textsOf } from 'pilot-ui/testing/boxes';
import { copies } from 'pilot-ui/testing/clipboard';
import { stopClock } from 'pilot-ui/testing/clock';
import { cssColour } from 'pilot-ui/testing/colours';
import { HeadedView, ViewOn } from '@/testing/dash';
import { answerAt, answered, answerOf, dimension, DIMENSIONS, row, WORDS } from '@/testing/dashboard';
import { point, seriesAt, week } from '@/testing/dashboard-series';
import { mount, newToasts } from '@/testing/mount';
import { ShellKeys } from '@/testing/shell-keys';

/** The catalogue with two attributes more, and a time dimension, by which a view stands over time. */
const CATALOGUE: Words = {
  ...WORDS,
  dimensions: {
    ...DIMENSIONS,
    dimensions: [
      ...DIMENSIONS.dimensions!,
      dimension('session_kind', 'attribute', { label: 'Session kind' }),
      dimension('model', 'attribute', { label: 'Model' }),
      dimension('qweek', 'time', { label: 'Quota week' }),
    ],
  },
};

/** The values of each in the view's scope: of Model one, of Session kind none. */
const COUNTS = new Map([
  ['project', 2],
  ['psession', 3],
  ['pturn', 5],
  ['conversation', 4],
  ['call', 1_016],
  ['source', 2],
  ['session_kind', 0],
  ['model', 1],
]);

interface HeadedProps {
  from: string;
  answer?: Rows;
  /** Each state a press moves the view to, and whether in place of the entry. */
  onMoved?: (written: string, replace?: boolean) => void;
  /** Each press on a star, in the list it stands in. */
  onStar?: (menu: 'by' | 'color', dimension: string, on: boolean) => void;
}

/** A view opened at the state `from` under its card's head, on `answer`: it goes where a press moves it, and a star pressed is a favorite of its list. */
function Headed({ from, answer, onMoved, onStar }: HeadedProps) {
  const [state, setState] = useState(() => readState(from));
  const [stars, setStars] = useState({ by: [] as string[], color: [] as string[] });
  const moved = (next: ViewState, replace?: boolean) => {
    onMoved?.(writeState(next), replace);
    setState(next);
  };
  const starred = (menu: 'by' | 'color') => ({
    favourites: stars[menu],
    onStar: (key: string, on: boolean) => {
      onStar?.(menu, key, on);
      setStars({ ...stars, [menu]: [...stars[menu].filter((each) => each !== key), ...(on ? [key] : [])] });
    },
  });
  return (
    <>
      <ShellKeys />
      <ViewOn
        state={state}
        answer={answer}
        words={CATALOGUE}
        head={
          <CardHeadFrame
            state={state}
            rows={answer}
            words={CATALOGUE}
            tools={null}
            options={null}
            addMeasure={<AddMeasureBody state={state} words={CATALOGUE} onState={moved} pending={false} onRemove={vi.fn()} menu={() => null} />}
            byPanel={(panel) => <ByList {...panel} {...starred('by')} counts={COUNTS} />}
            colorPanel={(panel) => <ColorList {...panel} {...starred('color')} />}
            onItems={vi.fn()}
            onState={moved}
          />
        }
      />
    </>
  );
}

type Screen = Awaited<ReturnType<typeof mount>>;

/** By's list or Color's, by its parts. */
const listOf = (screen: Screen, of: 'by' | 'color') => {
  const pop = screen.getByTestId(`dashboard.${of}.pop`);
  const at = (part: string) => pop.getByTestId(`dashboard.${of}.${part}`);
  return {
    pop,
    list: at('list'),
    search: at('search'),
    more: at('more'),
    groups: at('group'),
    labels: at('entry.label'),
    counts: at('entry.count'),
    muted: pop.css('.dash-dimrow.dim'),
    /** The text of every heading, a group under a rule having none. */
    headings: () => at('group').elements().map((group) => group.querySelector('.menu-head')?.textContent ?? null),
    labelsIn: (group: number) => textsOf(at('group').nth(group).getByTestId(`dashboard.${of}.entry.label`)),
    entry: (key: string) => {
      const item = pop.css(`[data-key="${key}"]`);
      return { item, pick: item.getByTestId(`dashboard.${of}.entry.pick`), star: item.getByTestId(`dashboard.${of}.entry.star`) };
    },
  };
};

describe('The card’s head', () => {
  test('holds By and the presentation, at the right + Measure, Color, Relative, and Options and Items, an icon each, and nothing later work brings', async () => {
    const screen = await mount(<Headed from="t=all&by=project&m=cost.sum&col=psession" />);

    await expect.element(screen.getByTestId('dashboard.by.words')).toHaveTextContent('Project');
    await expect.element(screen.getByTestId('dashboard.presentation.rows')).toHaveAttribute('aria-pressed', 'true');
    await expect.element(screen.getByTestId('dashboard.presentation.table')).toHaveAttribute('aria-pressed', 'false');
    await expect.element(screen.getByTestId('dashboard.color.words')).toHaveTextContent('Pilot session');
    await expect.element(screen.getByTestId('dashboard.relative')).toHaveAttribute('aria-pressed', 'false');
    const buttons = screen.getByTestId('dashboard.card.head').getByRole('button');
    expect(textsOf(buttons)).toEqual(['ByProject', 'Rows', 'Over time', 'Table', 'Measure', 'ColorPilot session', 'Relative', '', '']);
    await expect.element(buttons.nth(-2)).toHaveAccessibleName('Options');
    await expect.element(buttons.last()).toHaveAccessibleName('Items');
    expect(screen.getByTestId('dashboard.copy').query()).toBeNull();
    expect(screen.getByTestId('dashboard.csv').query()).toBeNull();
  });

  test('has no presentation pressed for a view in lanes, which are drawn elsewhere', async () => {
    const screen = await mount(<Headed from="t=all&by=project&p=lanes&m=cost.sum&col=source" />);
    const presentations = screen.getByRole('group', { name: 'Presentation' }).getByRole('button');
    await expect.element(presentations).toHaveLength(3);
    expect(textsOf(presentations)).toEqual(['Rows', 'Over time', 'Table']);
    expect(presentations.elements().map((button) => button.getAttribute('aria-pressed'))).toEqual(['false', 'false', 'false']);
  });
});

describe('The presentation’s control', () => {
  const PROJECTS = { Bikes: { 'cost.sum': 1.18, 'calls.count': 3 }, Recipes: { 'cost.sum': 1.11, 'calls.count': 13 } };
  const figures = { 'cost.sum': [1.18, 1.11], 'calls.count': [3, 13] };
  /** The rows of the two projects; two weeks, the running one the last; or two hours of the day. */
  const answer = (state: ViewState) => (isSeries(state) ? seriesAt(state, state.axis === 'hod' ? [point('9', []), point('10', [])] : [week(12, []), week(19, [])], figures) : answerAt(state, PROJECTS));

  const pressed = (buttons: Element[]) => buttons.filter((button) => button.getAttribute('aria-pressed') === 'true').map((button) => button.textContent);

  test('turns the view over time, by the week, then by the grain picked, each a new entry, By dimmed; and back to rows', async () => {
    stopClock('2026-11-22T22:00:00Z');
    const onState = vi.fn<(state: string, replace: boolean) => void>();
    const screen = await mount(<HeadedView cardHead from="t=all&by=project&m=cost.sum&m=calls.count&col=none" answer={answer} onState={onState} />);
    const presentation = screen.getByRole('group', { name: 'Presentation' }).getByRole('button');
    const grains = screen.getByRole('group', { name: 'Grain' }).getByRole('button');
    const by = screen.getByTestId('dashboard.by');
    const running = screen.getByTestId('dashboard.series.running');
    const names = screen.getByTestId('dashboard.series.name');
    await expect.element(presentation).toHaveLength(3);
    expect(textsOf(presentation)).toEqual(['Rows', 'Over time', 'Table']);
    expect(pressed(presentation.elements())).toEqual(['Rows']);
    expect(grains.query()).toBeNull();
    await expect.element(by).toHaveStyle({ opacity: '1' });

    await screen.getByTestId('dashboard.presentation.time').click();

    await expect.element(screen.getByTestId('dashboard.series.caption')).toHaveTextContent('Quota week');
    expect(pressed(presentation.elements())).toEqual(['Over time']);
    expect(textsOf(grains)).toEqual(['Week', 'Day', 'Weekday', 'Hour']);
    expect(pressed(grains.elements())).toEqual(['Week']);
    await expect.element(by).toHaveStyle({ opacity: '0.5' });
    await expect.element(running).toBeInTheDocument();

    await grains.nth(3).click();

    await expect.element(screen.getByTestId('dashboard.series.caption')).toHaveTextContent('Hour of day');
    expect(pressed(grains.elements())).toEqual(['Hour']);
    await expect.element(names.first()).toHaveTextContent('09:00');
    // No time falls on an hour's axis.
    expect(running.query()).toBeNull();

    await screen.getByTestId('dashboard.presentation.rows').click();

    await expect.element(screen.getByTestId('dashboard.row')).toHaveLength(2);
    expect(grains.query()).toBeNull();
    await expect.element(by).toHaveStyle({ opacity: '1' });
    expect(onState.mock.calls).toEqual([
      ['t=all&by=project&p=time,qweek&m=cost.sum&m=calls.count&col=none', false],
      ['t=all&by=project&p=time,hod&m=cost.sum&m=calls.count&col=none', false],
      ['t=all&by=project&m=cost.sum&m=calls.count&col=none', false],
    ]);
  });

  test('offers In order where the By has an order', async () => {
    const screen = await mount(<HeadedView cardHead from="t=all&by=pturn&m=cost.sum&col=none" answer={answer} />);
    const presentation = screen.getByRole('group', { name: 'Presentation' }).getByRole('button');
    await expect.element(presentation).toHaveLength(4);
    expect(textsOf(presentation)).toEqual(['Rows', 'In order', 'Over time', 'Table']);
  });
});

describe('By’s list', () => {
  test('hides those with one value or none behind "n hidden", unfolded muted; a search finds them', async () => {
    const screen = await mount(<Headed from="t=all&by=project&m=cost.sum" />);
    const by = screen.getByTestId('dashboard.by');
    const list = listOf(screen, 'by');

    await by.click();

    await expect.element(list.more).toHaveTextContent('2 hidden');
    expect(list.headings()).toEqual(['Parts', 'Attributes']);
    expect(textsOf(list.labels)).toEqual(['Project', 'Pilot session', 'Pilot turn', 'Conversation', 'Call', 'Source']);
    expect(textsOf(list.counts)).toEqual(['2', '3', '5', '4', '1,016', '2']);
    await expect.element(list.entry('project').item).toHaveClass('on');
    expect(list.muted.query()).toBeNull();
    await list.more.click();
    expect(list.more.query()).toBeNull();
    expect(textsOf(list.muted.getByTestId('dashboard.by.entry.label'))).toEqual(['Session kind', 'Model']);
    expect(textsOf(list.muted.getByTestId('dashboard.by.entry.count'))).toEqual(['0', '1']);
    await expect.element(list.labels).toHaveLength(8);

    // A search finds the hidden too, muted.
    await userEvent.keyboard('{Escape}');
    await expect.element(list.pop).not.toBeInTheDocument();
    await by.click();
    await expect.element(list.more).toHaveTextContent('2 hidden');
    await list.search.fill('MODEL');
    await expect.element(list.entry('model').item).toHaveClass('dim');
    expect(list.more.query()).toBeNull();
    await list.search.fill('no such dimension');
    await expect.element(list.labels).not.toBeInTheDocument();
    await expect.element(list.list).toMatchTextContent('No dimension of that name');
    // Esc in the search clears it, then closes the list.
    await userEvent.keyboard('{Escape}');
    await expect.element(list.search).toHaveValue('');
    await expect.element(list.more).toHaveTextContent('2 hidden');
    await userEvent.keyboard('{Escape}');
    await expect.element(list.pop).not.toBeInTheDocument();
  });

  test('takes a star on hover: a favorite rises to Favorites in the list’s own order, and a second press puts it back', async () => {
    const onStar = vi.fn();
    const screen = await mount(<Headed from="t=all&by=project&m=cost.sum" onStar={onStar} />);
    await screen.getByTestId('dashboard.by').click();
    const list = listOf(screen, 'by');
    const [source, call] = [list.entry('source'), list.entry('call')];
    await expect.element(source.star).toHaveStyle({ opacity: '0' });
    await source.item.hover();
    await expect.element(source.star).toHaveStyle({ opacity: '1' });

    await source.star.click();
    await call.item.hover();
    await call.star.click();

    expect(list.headings()[0]).toBe('Favorites');
    expect(list.labelsIn(0)).toEqual(['Call', 'Source']);
    await expect.element(source.star).toHaveAttribute('aria-pressed', 'true');
    await call.item.hover();
    await call.star.click();
    expect(list.labelsIn(0)).toEqual(['Source']);
    expect(list.labelsIn(1)).toEqual(['Project', 'Pilot session', 'Pilot turn', 'Conversation', 'Call']);
    expect(onStar.mock.calls).toEqual([
      ['by', 'source', true],
      ['by', 'call', true],
      ['by', 'call', false],
    ]);
  });
});

test('Color’s list is By’s with its stars, no counts, None and Token kind under a rule after it; a pick colors the view, a new entry', async () => {
  const [onMoved, onStar] = [vi.fn(), vi.fn()];
  const screen = await mount(<Headed from="t=all&by=project&m=cost.sum&col=none" onMoved={onMoved} onStar={onStar} />);
  const [color, words] = [screen.getByTestId('dashboard.color'), screen.getByTestId('dashboard.color.words')];
  await expect.element(words).toHaveTextContent('None');
  const list = listOf(screen, 'color');

  await color.click();
  await expect.element(list.groups).toHaveLength(3);
  expect(list.headings()).toEqual(['Parts', 'Attributes', null]);
  expect(list.labelsIn(2)).toEqual(['None', 'Token kind']);
  await expect.element(list.groups.last()).toHaveStyle({ borderTopWidth: '1px' });
  await expect.element(list.entry('~').item).toHaveClass('on');
  expect(list.entry('~').star.query()).toBeNull();
  expect(list.counts.query()).toBeNull();
  await expect.element(list.entry('call').item).toBeVisible();

  await list.entry('token_kind').item.hover();
  await list.entry('token_kind').star.click();
  await expect.element(list.groups).toHaveLength(4);
  expect(list.labelsIn(0)).toEqual(['Token kind']);
  expect(onStar.mock.calls).toEqual([['color', 'token_kind', true]]);
  await list.search.fill('session');
  await expect.element(list.labels).toHaveLength(2);
  expect(textsOf(list.labels)).toEqual(['Pilot session', 'Session kind']);
  await list.entry('psession').pick.click();

  await expect.element(words).toHaveTextContent('Pilot session');
  await expect.element(list.pop).not.toBeInTheDocument();
  await color.click();
  await list.entry('~').pick.click();
  await expect.element(words).toHaveTextContent('None');
  expect(onMoved.mock.calls).toEqual([
    ['t=all&by=project&m=cost.sum&col=psession', undefined],
    ['t=all&by=project&m=cost.sum&col=none', undefined],
  ]);
});

describe('Relative', () => {
  const COST = answered('cost.sum', 'Cost', { median: 0.86, over: '3 ended Pilot sessions' });
  const sessions = answerOf([COST], [row('s1', '#2 Tidy the ride notes', [1.18]), row('s2', '#2 Sort the spices', [0.86]), row('s3', 'Project chat', [0.25])]);

  test('reads each figure as a multiple of its median, a look, the entry in place; a second press takes it off', async () => {
    const onMoved = vi.fn();
    const screen = await mount(<Headed from="t=all&by=psession&m=cost.sum&col=none" answer={sessions} onMoved={onMoved} />);
    const relative = screen.getByTestId('dashboard.relative');
    const figure = screen.getByTestId('dashboard.row').first().getByTestId('dashboard.row.value');
    await expect.element(figure).toHaveTextContent('$1.18 · 52%');

    await relative.click();

    await expect.element(relative).toHaveAttribute('aria-pressed', 'true');
    await expect.element(figure).toHaveTextContent('1.4×');
    await relative.click();
    await expect.element(figure).toHaveTextContent('$1.18 · 52%');
    expect(onMoved.mock.calls).toEqual([
      ['t=all&by=psession&m=cost.sum&col=none&rel=1', true],
      ['t=all&by=psession&m=cost.sum&col=none', true],
    ]);
  });

  test('is greyed over a table, where a press does nothing', async () => {
    const onMoved = vi.fn();
    const screen = await mount(<Headed from="t=all&by=psession&p=table&m=cost.sum&col=none" answer={sessions} onMoved={onMoved} />);
    const relative = screen.getByTestId('dashboard.relative');
    await expect.element(relative).toHaveAttribute('aria-disabled', 'true');

    await relative.click({ force: true });

    expect(onMoved).not.toHaveBeenCalled();
    await expect.element(relative).toHaveAttribute('aria-pressed', 'false');
  });
});

test('a table’s Copy puts every row on the clipboard tab-separated, the All row first, and CSV downloads them comma-separated', async () => {
  const answer = answerOf(
    [answered('cost.sum', 'Cost'), answered('calls.count', 'Calls', { format: 'count', aggregate: 'count' })],
    [row('b1', 'Bikes', [1.25, 3], { n: [3, 3] }), row('r1', 'Recipes', [1.25, 13], { n: [13, 13] })],
  );
  const lines = [
    ['Project', 'Cost', 'n', 'Calls', 'n', 'Share'],
    ['All', 2.5, 16, 16, 16, 1],
    ['Bikes', 1.25, 3, 3, 3, 0.5],
    ['Recipes', 1.25, 13, 13, 13, 0.5],
  ];
  const toasts = newToasts();
  const screen = await mount(<Headed from="t=all&by=project&p=table&m=cost.sum&m=calls.count&col=none" answer={answer} />, { toasts });
  const copied = copies();
  const copy = screen.getByTestId('dashboard.copy');

  await copy.click();
  await expect.element(copy).toHaveAttribute('data-copy-state', 'success');
  await expect.element(copy.css('.lucide-check')).toHaveStyle({ color: cssColour('hsl(var(--success))') });
  expect(toasts.showSuccess.mock.calls).toEqual([['Rows copied']]);
  expect(await copied.text()).toBe(lines.map((line) => line.join('\t')).join('\n'));

  // The file is caught at its link, which would leave it in the browser's downloads.
  const [made, pressed] = [vi.spyOn(URL, 'createObjectURL'), vi.spyOn(HTMLAnchorElement.prototype, 'click').mockReturnValue(undefined)];
  await screen.getByTestId('dashboard.csv').click();
  expect(pressed).toHaveBeenCalledOnce();
  const link = pressed.mock.contexts[0] as HTMLAnchorElement;
  expect(link.download).toBe('dashboard-project.csv');
  expect(link.href).toBe(made.mock.results[0].value);
  expect(await (made.mock.calls[0][0] as Blob).text()).toBe(lines.map((line) => line.join(',')).join('\n'));
});
