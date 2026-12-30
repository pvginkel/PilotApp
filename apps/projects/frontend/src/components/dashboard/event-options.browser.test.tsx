/**
 * The kinds of event in Options as they are drawn (event-options.tsx; F164.2, F164.6): the errors over
 * the others and alone on until chosen, each kind with its sign, the dot for the labeller's own. Which
 * kinds are drawn once one is turned over is events.test.ts's.
 */

import { expect, test, vi } from 'vitest';
import type { ViewState } from '@/lib/dashboard/state';
import { boxOf } from 'pilot-ui/testing/boxes';
import { HeadedView } from '@/testing/dash';
import { day, seriesAt, strip } from '@/testing/dashboard-series';
import { mount } from '@/testing/mount';

const DAYS = [9, 10, 11].map((of) => day(of, []));
const FROM = 't=all&by=project&p=time,day&m=cost.sum&col=none';
const onDays = (state: ViewState) => seriesAt(state, DAYS, { 'cost.sum': [1, 1, 1] });

/** Two kinds of Pilot's own that are errors, one that is none, and the labeller's. */
const EVENTS = strip([[DAYS[1].key, [1, 1, 1, 1]]], {
  kinds: [
    { key: 'api_error', label: 'API error', is_error: true, total: 1 },
    { key: 'hook_error', label: 'Hook error', is_error: true, total: 1 },
    { key: 'compaction', label: 'Compaction', is_error: false, total: 1 },
    { key: 'burnt', label: 'Burnt', is_error: false, total: 1 },
  ],
});

test('The kinds of event have a switch each with its sign, the errors first and alone on; one turned over twice is as it was', async () => {
  const onState = vi.fn<(state: string, replace: boolean) => void>();
  const screen = await mount(<HeadedView cardHead from={FROM} answer={onDays} events={EVENTS} onState={onState} />);
  const panel = screen.getByTestId('dashboard.options.panel');
  const group = (name: string) => panel.getByRole('group', { name, exact: true });
  const on = (name: string) =>
    group(name)
      .getByRole('switch')
      .elements()
      .map((each) => each.getAttribute('aria-checked'));
  const option = (kind: string) => screen.getByTestId(`dashboard.options.event.${kind}`);

  await screen.getByTestId('dashboard.options').click();

  await expect.element(panel).toBeVisible();
  expect(boxOf(group('Error events')).top).toBeLessThan(boxOf(group('Other events')).top);
  expect(on('Error events')).toEqual(['true', 'true']);
  expect(on('Other events')).toEqual(['false', 'false']);
  expect(panel.getByTestId('dashboard.event-sign').elements()).toHaveLength(4);
  // The labeller's own kind has the dot.
  expect(option('burnt').css('.evglyph.dot').elements()).toHaveLength(1);
  expect(panel.css('.evglyph.dot').elements()).toHaveLength(1);

  await option('compaction').click();
  await option('compaction').click();

  await expect.element(option('compaction')).toHaveAttribute('aria-checked', 'false');
  expect(onState.mock.calls).toEqual([
    [`${FROM}&ev=compaction`, true],
    [FROM, true],
  ]);
});
