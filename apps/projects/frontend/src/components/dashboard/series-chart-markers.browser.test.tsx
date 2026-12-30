/**
 * A series' markers as they are drawn (series-chart.tsx; F164.3): dashed lines at their moments, those
 * of a changed role in a colour of their own, their labels where the browser measures them to meet no
 * other, the pointer's panel naming those of its point, six at the most; and those picked, painted with
 * the plot, which a render of the card leaves alone, and after a drag in its window. Where each stands and
 * in which words is series-markers.test.ts's.
 */

import { expect, test } from 'vitest';
import { page } from 'vitest/browser';
import type { Heads } from '@/hooks/use-measure-heads';
import type { Series } from '@/lib/dashboard/series-layout';
import { readState, type ViewState } from '@/lib/dashboard/state';
import { boxOf } from 'pilot-ui/testing/boxes';
import { drag, letGo, placeOn, pointAt, tipHeads, tipLines } from '@/testing/chart-pointer';
import { HeadedView, ViewOn } from '@/testing/dash';
import { day, seriesAt, shift, version, week } from '@/testing/dashboard-series';
import { mount } from '@/testing/mount';

/** Twenty days, from the 3rd of November on, and the place of Friday the 13th, the first of the five that have a marker. */
const DAYS = Array.from({ length: 20 }, (_, at) => day(at + 3, []));
const FRIDAY = 10;

/** Eight markers: a version of the oven a day, and on the Friday the pan's too and both roles' new model. */
const MARKERS: Series['markers'] = [
  ...[13, 14, 15, 16, 17].map((of, at) => version(`2026-11-${of}T08:00:00Z`, `2.1.32${at + 1}`, '2.1.318')),
  { ...version('2026-11-13T08:00:00Z', '0.4.0', '0.3.1'), kind: 'pan_version' },
  shift('2026-11-13T08:00:20Z', 'cook', 'claude-opus-5-5'),
  shift('2026-11-13T13:00:20Z', 'mender', 'claude-sonnet-5-5', 'claude-sonnet-4-6'),
];

test('The markers stand as dashed lines at their moments, a version first seen and a change of a role’s model apart, no label over another; the pointer names those of its point, six at the most', async () => {
  await page.viewport(1500, 1100);
  const byDay = readState('t=all&by=project&p=time,day&m=cost.sum&col=none');
  const byWeek = readState('t=all&by=project&p=time,qweek&m=cost.sum&col=none');
  const screen = await mount(<ViewOn state={byDay} answer={seriesAt(byDay, DAYS, { 'cost.sum': DAYS.map(() => 1) }, { markers: MARKERS })} />);
  const markers = screen.getByTestId('dashboard.series.marker');
  const labels = screen.getByTestId('dashboard.series.marker.label');

  await expect.element(markers).toHaveLength(8);
  const [shifts, versions] = [screen.css('line.marker.shift'), screen.css('line.marker:not(.shift)')];
  expect(shifts.elements()).toHaveLength(2);
  expect(new Set([shifts, versions].map((lines) => getComputedStyle(lines.first().element()).stroke)).size).toBe(2);
  // Each within the place of its day, the five of the third week.
  const across = boxOf(screen.getByTestId('dashboard.series.surface')).width / DAYS.length;
  for (const line of markers.elements()) {
    const x = Number(line.getAttribute('x1')) - 74;
    expect(x).toBeGreaterThan(FRIDAY * across);
    expect(x).toBeLessThan((FRIDAY + 5) * across);
  }

  const labelled = labels.elements().map((label) => (label as SVGTextElement).getBBox());
  expect(labelled.length).toBeGreaterThan(1);
  expect(labelled.length).toBeLessThan(8);
  for (const [index, one] of labelled.entries()) {
    for (const other of labelled.slice(index + 1)) {
      const apart = one.x + one.width <= other.x || other.x + other.width <= one.x || Math.abs(one.y - other.y) > 6;
      expect(apart, JSON.stringify([one.x, one.y, other.x, other.y])).toBe(true);
    }
  }
  expect(labels.filter({ hasText: 'Oven version 2.1.321' }).elements()).toHaveLength(1);

  await pointAt(placeOn(FRIDAY + 0.5, DAYS.length));
  expect(tipHeads()).toEqual([expect.stringMatching(/^Fri /), '4 markers']);
  expect(tipLines().filter((line) => !line.startsWith('Cost'))).toEqual([
    expect.stringMatching(/^Oven version 2\.1\.321, first seen .* \(the one before it: 2\.1\.318\)$/),
    expect.stringMatching(/^Pan version 0\.4\.0, first seen .* \(the one before it: 0\.3\.1\)$/),
    expect.stringMatching(/^cook: claude-opus-4-5 → claude-opus-5-5 high, from /),
    expect.stringMatching(/^mender: claude-sonnet-4-6 → claude-sonnet-5-5 high, from /),
  ]);
  await pointAt(placeOn(0.5, DAYS.length));
  expect(tipHeads()).toHaveLength(1);

  // The week holds all eight.
  await screen.rerender(<ViewOn state={byWeek} answer={seriesAt(byWeek, [-2, 5, 12, 19].map((of) => week(of, [])), { 'cost.sum': [1, 1, 1, 1] }, { markers: MARKERS })} />);
  await expect.element(screen.getByTestId('dashboard.series.caption')).toHaveTextContent('Quota week');
  await expect.element(markers).toHaveLength(8);
  await pointAt(placeOn(2.5, 4));
  expect(tipHeads().at(-1)).toBe('8 markers');
  expect(tipLines().at(-1)).toBe('and 2 more');
  expect(screen.getByTestId('dashboard.tip').css('.marker').elements()).toHaveLength(6);
});

const Panel: Heads['panel'] = () => <p>The heading’s panel</p>;

test('The markers picked are painted with the plot, which a render of the card leaves alone, and follow a drag that zooms', async () => {
  await page.viewport(1500, 1100);
  const marked = (state: ViewState) => seriesAt(state, DAYS, { 'cost.sum': DAYS.map(() => 1), 'calls.count': DAYS.map(() => 2) }, { markers: MARKERS });
  const screen = await mount(<HeadedView cardHead from="t=all&by=project&p=time,day&m=cost.sum&m=calls.count&col=none&mk=model" answer={marked} panel={Panel} />);
  const plot = screen.getByTestId('dashboard.series');
  const markers = screen.getByTestId('dashboard.series.marker');
  await expect.element(markers).toHaveLength(2);
  const nodes = () => Array.from(plot.element().querySelectorAll('*'));
  for (const node of nodes()) node.classList.add('kept');

  // The heading's panel opened: the card renders.
  const cost = screen.getByTestId('dashboard.measure').first();
  const opened = screen.getByText('The heading’s panel');
  await cost.hover();
  await cost.getByTestId('dashboard.measure.menu').click();
  await expect.element(opened).toBeVisible();
  expect(nodes().length).toBeGreaterThan(20);
  expect(nodes().filter((node) => !node.classList.contains('kept'))).toEqual([]);
  await cost.getByTestId('dashboard.measure.menu').click();
  await expect.element(opened).not.toBeInTheDocument();

  const at = (place: number) => placeOn(FRIDAY + place, DAYS.length);
  // Under the hand the plot is painted in its window: the whole axis stands still.
  await drag([at(0.1), at(2)], 'Right');
  await letGo('Right');
  await expect.element(markers).toHaveLength(2);

  await drag([at(0.2), at(1.8)]);
  await letGo();
  await expect.element(screen.getByTestId('dashboard.window.words')).toMatchTextContent(/ · 2 of 20 days \(zoomed\)$/);
  await expect.element(markers).toHaveLength(2);
  // Wide enough now, both have their labels.
  await expect.element(screen.getByTestId('dashboard.series.marker.label')).toHaveLength(2);
});
