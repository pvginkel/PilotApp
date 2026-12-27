/**
 * What a series draws, chosen in Options (series-options.tsx; F164.2): its columns, its dots, its medians
 * and its band, each gone from the plot as it is turned off, one that no point in view can draw greyed
 * with its setting kept; the choice of the dots, automatic until picked, and what it chose behind its
 * circled i; the band's length, two fields taken as each ends on a number; and a switch per kind of
 * marker with its count of those in view. Which part is greyed, in which words, and the kinds' counts
 * are series-options.test.ts's.
 */

import { describe, expect, test, vi } from 'vitest';
import { userEvent } from 'vitest/browser';
import { answerKey, type ViewState } from '@/lib/dashboard/state';
import { HeadedView } from '@/testing/dash';
import { day, ordered, panel, point, quartiles, ratio, series, seriesAt, shift, version } from '@/testing/dashboard-series';
import { mount } from '@/testing/mount';
import { drawn, panelOf } from '@/testing/plot';

/** `count` Pilot turns in order, a minute apart. */
const turns = (count: number) => Array.from({ length: count }, (_, at) => ordered(new Date(Date.UTC(2026, 10, 12, 10, at)).toISOString(), [at + 1]));

const IN_ORDER = 't=all&by=pturn&p=order&m=cost.sum&col=none';

const moves = () => vi.fn<(state: string, replace: boolean) => void>();

/** Options by its parts, its panel open. */
async function optionsOf(screen: Awaited<ReturnType<typeof mount>>) {
  const part = (name: string) => screen.getByTestId(`dashboard.options.${name}`);
  const pane = part('panel');
  const open = async () => {
    await screen.getByTestId('dashboard.options').click();
    await expect.element(pane).toBeVisible();
  };
  const group = (name: string) => pane.getByRole('group', { name, exact: true });
  await open();
  return {
    open,
    panel: pane,
    part,
    group,
    /** The choice of the dots that holds. */
    picked: () =>
      group('Dots')
        .getByRole('button')
        .elements()
        .filter((button) => button.getAttribute('aria-pressed') === 'true')
        .map((button) => button.textContent),
    /** The kinds of marker, each its name and its count. */
    kinds: () => group('Markers').css('.l').elements().map((kind) => Array.from(kind.childNodes, (each) => each.textContent).join(' ')),
  };
}

describe('Options over a series', () => {
  const TURNS = turns(20);
  /** A sum of twenty turns, with a median and a band from the sixth on. */
  const summed = (state: ViewState) =>
    series('turn_seq', [panel('cost.sum', { label: 'Cost', stacks: true, median: 10, over: '20 Pilot turns', band: TURNS.map((_, at) => (at < 5 ? null : quartiles([at - 3, at - 1, at]))) })], TURNS, {
      address: `#dash/${answerKey(state)}`,
    });

  test('has its columns, its medians and its band on until each is turned off and gone from the plot; its dots, which a sum’s columns leave no room for, once the columns are off; and the length of a band that is drawn', async () => {
    const screen = await mount(<HeadedView cardHead from={IN_ORDER} answer={summed} />);
    const { columns, dots, median, rolling, band } = panelOf(screen, 0);
    const { part, picked } = await optionsOf(screen);
    const switches = ['cols', 'med', 'band'].map(part);

    for (const each of switches) await expect.element(each).toHaveAttribute('aria-checked', 'true');
    for (const each of [columns, median, rolling, band]) await expect.element(each).toHaveLength(1);
    // A sum draws its columns, and so no dots.
    await expect.element(part('dots')).toHaveAttribute('title', 'No panel here draws dots: a sum draws columns');
    await expect.element(part('dots.all')).toBeDisabled();
    expect(part('dots.info').query()).toBeNull();

    await part('cols').click();
    await expect.element(columns).not.toBeInTheDocument();
    await expect.element(dots).toHaveLength(1);
    await expect.element(part('dots.none')).toBeEnabled();
    await part('dots.none').click();
    await expect.element(dots).not.toBeInTheDocument();
    await part('med').click();
    await expect.element(median).not.toBeInTheDocument();
    expect(rolling.query()).toBeNull();
    await expect.element(band).toHaveLength(1);
    await expect.element(part('length.read')).toBeEnabled();
    await part('band').click();
    await expect.element(band).not.toBeInTheDocument();

    for (const each of switches) await expect.element(each).toHaveAttribute('aria-checked', 'false');
    expect(picked()).toEqual(['None']);
    // The length goes with the band.
    await expect.element(part('length.read')).toBeDisabled();
    await expect.element(part('length.before')).toBeDisabled();
  });

  test('greys what no point in view can draw, a press on it changing nothing', async () => {
    const onState = moves();
    // A ratio by the weekday, whose values come round again.
    const weekdays = (state: ViewState) => series('weekday', [ratio('r:per_call', { label: 'Cost per call', median: 1 })], [1, 2, 3, 4, 5].map((of) => point(of, [of])), { address: `#dash/${answerKey(state)}` });
    const screen = await mount(<HeadedView cardHead from="t=all&by=project&p=time,weekday&m=r:per_call&col=none" answer={weekdays} onState={onState} />);
    const { part, group } = await optionsOf(screen);

    await expect.element(part('cols')).toHaveAttribute('title', 'No measure here draws columns: a sum does');
    await expect.element(part('band')).toHaveAttribute('title', 'No panel here has a band');
    for (const greyed of ['cols', 'band']) {
      await expect.element(part(greyed)).toHaveAttribute('aria-disabled', 'true');
      await part(greyed).click({ force: true });
      await expect.element(part(greyed)).toHaveAttribute('aria-checked', 'true');
    }
    await expect.element(part('med')).not.toHaveAttribute('aria-disabled');
    expect(group('Markers').query()).toBeNull();
    expect(onState).not.toHaveBeenCalled();
  });
});

test('The choice of the dots is automatic until picked, its circled i saying what it chose of those in view, in a window anew; a pick is told though it changes nothing', async () => {
  const onState = moves();
  const TURNS = turns(204);
  const medians = (state: ViewState) => seriesAt(state, TURNS, { 'cost.median': TURNS.map((_, at) => at + 1) });
  const screen = await mount(<HeadedView cardHead from="t=all&by=pturn&p=order&m=cost.median&col=none" answer={medians} onState={onState} />);
  const { dots } = panelOf(screen, 0);
  const words = screen.getByTestId('dashboard.options.dots.info.words');
  const { open, panel: pane, part, picked } = await optionsOf(screen);

  expect(picked()).toEqual(['The outliers']);
  await part('dots.info').click();
  await expect.element(words).toHaveTextContent('Automatic: 204 dots in view, more than 200, so the outliers alone');
  // Esc closes the words alone, and then the panel.
  await userEvent.keyboard('{Escape}');
  await expect.element(words).not.toBeInTheDocument();
  await expect.element(pane).toBeVisible();
  await userEvent.keyboard('{Escape}');
  await expect.element(pane).not.toBeInTheDocument();

  await screen.getByTestId('dashboard.window.in').click();
  await expect.element(screen.getByTestId('dashboard.window.words')).toMatchTextContent(/ · 102 of 204 Pilot turns \(zoomed\)$/);
  await expect.poll(() => drawn(dots)).toEqual([102]);
  await open();
  expect(picked()).toEqual(['All']);
  await part('dots.info').click();
  await expect.element(words).toHaveTextContent('Automatic: 102 dots in view, so every one');
  await userEvent.keyboard('{Escape}');
  await expect.element(words).not.toBeInTheDocument();

  await part('dots.all').click();

  await expect.element(part('dots.info')).not.toBeInTheDocument();
  expect(picked()).toEqual(['All']);
  expect(onState.mock.lastCall).toEqual([expect.stringMatching(/&dw=dots:all&z=[\d.]+,[\d.]+$/), true]);
  await userEvent.keyboard('{Escape}');
  await expect.element(pane).not.toBeInTheDocument();
  await screen.getByTestId('dashboard.window.fit').click();
  // Picked, it holds past 200.
  await expect.poll(() => drawn(dots)).toEqual([204]);
});

test('The band’s length is two numbers, live though the band draws nothing: a shorter one brings it back; each is taken as its field ends on it, and what is no number gives way', async () => {
  const onState = moves();
  const TURNS = turns(6);
  /** Six turns too few for a band at the numbers the view opens on, and with one from the third on once 2 are drawn before it. */
  const NONE = TURNS.map(() => null);
  const BAND = [null, null, ...[2, 3, 4, 5].map((at) => quartiles([at - 1, at, at + 1]))];
  const rolled = (state: ViewState) =>
    series('turn_seq', [panel('cost.sum', { label: 'Cost', stacks: true, band: state.roll.before === 2 ? BAND : NONE })], TURNS, { address: `#dash/${answerKey(state)}`, roll: state.roll });
  const screen = await mount(<HeadedView cardHead from={IN_ORDER} answer={rolled} onState={onState} />);
  const { band } = panelOf(screen, 0);
  const said = screen.getByTestId('dashboard.series.said');
  const { part } = await optionsOf(screen);
  const [reads, before] = [part('length.read'), part('length.before')];

  await expect.element(part('band')).toHaveAttribute('title', 'Too few items here for the band’s length');
  expect(band.query()).toBeNull();
  await expect.element(reads).toHaveValue(10);
  await expect.element(before).toHaveValue(15);

  await reads.fill('3');
  // Typed on, it is no length yet.
  expect(onState).not.toHaveBeenCalled();
  await userEvent.keyboard('{Tab}');
  await expect.element(before).toHaveFocus();
  await before.fill('2');
  await userEvent.keyboard('{Enter}');

  await expect.element(band).toHaveLength(1);
  await expect.element(said).toMatchTextContent(/ · band: rolling median and IQR of the previous 3 Pilot turns, from the 3rd on$/);
  await expect.element(part('band')).not.toHaveAttribute('aria-disabled');
  await expect.element(before).toHaveFocus();
  expect(onState.mock.calls).toEqual([
    [`${IN_ORDER}&roll=3,15`, true],
    [`${IN_ORDER}&roll=3,2`, true],
  ]);

  for (const none of ['', '0', '2.5']) {
    await reads.fill(none);
    await userEvent.keyboard('{Enter}');
    await expect.element(reads).toHaveValue(3);
  }
  expect(onState).toHaveBeenCalledTimes(2);
  await userEvent.keyboard('{ArrowUp}');
  await expect.element(said).toMatchTextContent(/ previous 4 Pilot turns/);
  expect(onState.mock.calls.slice(2)).toEqual([[`${IN_ORDER}&roll=4,2`, true]]);
});

describe('The kinds of marker', () => {
  const DAYS = Array.from({ length: 20 }, (_, at) => day(at + 1, []));
  const FROM = 't=all&by=project&p=time,day&m=cost.sum&col=none';
  /** Eight markers over five days, from the 11th to the 15th. */
  const MARKERS = [
    ...[11, 12, 13, 14, 15].map((of, at) => version(`2026-11-${of}T08:00:00Z`, `1.${at + 1}`)),
    { ...version('2026-11-11T08:00:00Z', '0.4', '0.3'), kind: 'pan_version' },
    shift('2026-11-11T08:00:20Z', 'cook', 'claude-opus-5-5'),
    shift('2026-11-11T13:00:20Z', 'mender', 'claude-sonnet-5-5'),
  ];
  const marked = (state: ViewState) => seriesAt(state, DAYS, { 'cost.sum': DAYS.map(() => 1) }, { markers: MARKERS });

  test('have a switch each, its count of those in view; one turned off is drawn nowhere, its count standing', async () => {
    const onState = moves();
    const screen = await mount(<HeadedView cardHead from={FROM} answer={marked} onState={onState} />);
    const markers = screen.getByTestId('dashboard.series.marker');
    const { panel: pane, part, kinds } = await optionsOf(screen);
    await expect.element(markers).toHaveLength(8);
    expect(kinds()).toEqual(['Oven version 5', 'Pan version 1', 'Model and effort 2']);

    await part('marker.oven_version').click();

    await expect.element(markers).toHaveLength(3);
    await expect.element(pane).toBeVisible();
    expect(kinds()).toEqual(['Oven version 5', 'Pan version 1', 'Model and effort 2']);
    await expect.element(part('marker.oven_version')).toHaveAttribute('aria-checked', 'false');
    // Every other kind of the catalogue's.
    expect(onState.mock.calls).toEqual([[`${FROM}&mk=model,pan_version`, true]]);
  });

  test('stand in a window with none, each counting 0; every kind on again is no choice', async () => {
    const onState = moves();
    const [first, last] = [DAYS[15].starts_at!, DAYS[19].ends_at!].map((at) => Date.parse(at) / 1000);
    const screen = await mount(<HeadedView cardHead from={`${FROM}&mk=model,pan_version&z=${first},${last}`} answer={marked} onState={onState} />);
    const markers = screen.getByTestId('dashboard.series.marker');
    await expect.element(screen.getByTestId('dashboard.window.words')).toMatchTextContent(/ · 5 of 20 days \(zoomed\)$/);
    await expect.element(screen.getByTestId('dashboard.series.panel')).toHaveLength(1);
    expect(markers.query()).toBeNull();
    const { panel: pane, part, kinds } = await optionsOf(screen);
    expect(kinds()).toEqual(['Oven version 0', 'Pan version 0', 'Model and effort 0']);

    await part('marker.oven_version').click();

    expect(onState.mock.calls).toEqual([[`${FROM}&z=${first},${last}`, true]]);
    await userEvent.keyboard('{Escape}');
    await expect.element(pane).not.toBeInTheDocument();
    await screen.getByTestId('dashboard.window.fit').click();
    await expect.element(markers).toHaveLength(8);
  });
});
