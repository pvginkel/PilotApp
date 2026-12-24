/** Pilot's button on an item that is Pilot's (F13.7), whose press goes to the work item that does it. */

import { useLocation } from '@tanstack/react-router';
import { expect, test } from 'vitest';
import { PilotsButton } from '@/components/timeline/pilots';
import { mount } from '@/testing/mount';
import { AT_PROJECT, OnTimeline } from '@/testing/on-timeline';

const ROTATING = '00000000-0000-4000-8000-0000000000b1';

/** The press the entry the router is at carries, which a landing goes to again where it is later (use-reached.ts). */
function Press() {
  return <output data-testid="press">{useLocation().state.press}</output>;
}

test('“Doing it” pressed again goes again to the work item that does it, each press later than the one before, so that it lands each time (F185.6)', async () => {
  const screen = await mount(
    <OnTimeline>
      <PilotsButton pilots={{ doing: 'doing', work: { id: ROTATING, title: 'Rotating the CI token' }, pulse: true }} testId="pilots" />
      <Press />
    </OnTimeline>,
  );
  const button = screen.getByTestId('pilots');
  const press = () => Number(screen.getByTestId('press').element().textContent);
  await expect.element(button).toHaveTextContent('Doing it');
  let last = press();
  expect(last).toBe(0);
  for (let pressed = 0; pressed < 2; pressed += 1) {
    await button.click();
    await expect.poll(press).toBeGreaterThan(last);
    await expect.element(screen.getByTestId('address')).toHaveTextContent(`${AT_PROJECT}/items/${ROTATING}`);
    last = press();
  }
});
