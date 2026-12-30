/**
 * The focus in a series as it is drawn (series-chart.tsx; F164.7): a ring at each point that holds it, its
 * label, one for neighbouring points, which a gesture draws anew with the plot, the pointer's panel naming
 * a point that holds it after its ring; and the label as its control, which the plot's own press gives way
 * to. Where a label stands and what it says is series-focus.test.ts's.
 */

import { expect, test, vi } from 'vitest';
import { page, userEvent } from 'vitest/browser';
import type { Drills } from '@/hooks/use-drills';
import type { FocusMoves } from '@/hooks/use-focus';
import { boxOf } from 'pilot-ui/testing/boxes';
import { stopClock } from 'pilot-ui/testing/clock';
import { HeadedView } from '@/testing/dash';
import { day, panel, series } from '@/testing/dashboard-series';
import { mount } from '@/testing/mount';

const STATE = 't=all&by=project&p=time,day&m=calls.count&m=calls.max.psession&col=none&f=psession:s2&dw=dots:none';

/** Twenty days, the sixth to the tenth holding the focus, their figures alike. */
const DAYS = Array.from({ length: 20 }, (_, at) => day(at + 1, [3, 6], { focus: at >= 5 && at < 10 }));
const ANSWER = series('day', [panel('calls.count', { label: 'Calls', format: 'count', median: 2 }), panel('calls.max.psession', { label: 'Calls per Pilot session, max', format: 'count', aggregate: 'max', kind: 'point', median: 4 })], DAYS, { address: `#dash/${STATE}` });

test('In a series the focus is ringed at each point that holds it, neighbours sharing a label that names it; a zoom moves the label with the plot, and a press on it drops the focus and drills nowhere', async () => {
  stopClock('2026-11-22T22:00:00Z');
  await page.viewport(1280, 1100);
  const focus = { open: vi.fn<FocusMoves['open']>(), drop: vi.fn<FocusMoves['drop']>(), opening: false };
  const drill = { point: vi.fn(), item: vi.fn() } satisfies NonNullable<Drills['series']>;
  const screen = await mount(<HeadedView cardHead from={STATE} answer={() => ANSWER} label={(dimension, value) => (dimension === 'psession' && value === 's2' ? 'Project chat' : '')} focus={focus} drills={{ rows: undefined, series: drill }} />);
  await expect.element(screen.getByTestId('dashboard.series')).toBeVisible();

  // One label for the days it stands over, none over another.
  const labels = screen.getByTestId('dashboard.series.focus');
  await expect.element(labels).toHaveLength(4);
  for (const label of labels.elements()) expect(label.textContent).toMatch(/^◎ Project chat, [\d.]+×$/);
  const [first, next] = [boxOf(labels.nth(0)), boxOf(labels.nth(1))];
  expect(next.x).toBeGreaterThan(first.x + first.width);

  const rings = screen.css('path.focusring').first();
  expect(rings.element().getAttribute('d')!.split('M').length - 1).toBe(5);
  const surface = boxOf(screen.getByTestId('dashboard.series.surface'));
  const { x, width } = (rings.element() as SVGPathElement).getBBox();
  const left = boxOf(screen.getByTestId('dashboard.series')).x;
  expect(left + x + 9).toBeCloseTo(surface.x + (5.5 * surface.width) / 20, 0);
  expect(left + x + width - 9).toBeCloseTo(surface.x + (9.5 * surface.width) / 20, 0);

  const head = screen.getByTestId('dashboard.tip').css('.t').first();
  const over = (days: number) => userEvent.pointer([{ coords: { x: surface.x + (days * surface.width) / 20, y: surface.y + 60 } }]);
  await over(6.5);
  await expect.element(head).toMatchTextContent(/^◎ /);
  await over(12.5);
  await expect.element(head).not.toMatchTextContent(/◎/);

  // A gesture draws the label with the rest of the plot.
  const label = labels.first();
  const was = boxOf(label).x;
  await screen.getByTestId('dashboard.window.in').click();
  await expect.poll(() => boxOf(label).x).not.toBeCloseTo(was, 0);

  await label.hover();
  await expect.element(screen.getByTestId('dashboard.tip')).not.toBeVisible();
  await label.click();

  expect(focus.drop).toHaveBeenCalledTimes(1);
  expect(drill.point).not.toHaveBeenCalled();
  expect(drill.item).not.toHaveBeenCalled();
});
