/** A run under way (F26.1): its pulse, which moves under either motion (D175), and its running time beside it, told by the wall clock. */

import { afterEach, describe, expect, test, vi } from 'vitest';
import { commands } from 'vitest/browser';
import { Live } from '@/components/timeline/work';
import { mount } from '@/testing/mount';

const STARTED = '2026-10-20T09:00:00Z';
const MINUTE = 60_000;

afterEach(() => {
  vi.useRealTimers();
});

describe('A run under way', () => {
  test('has a pulse that keeps moving under reduced motion, as under no preference', async () => {
    const screen = await mount(<Live since={null} scope="timeline.work" />);
    const pulse = screen.css('.pulse');
    await expect.element(pulse).toBeVisible();

    for (const reducedMotion of ['reduce', 'no-preference'] as const) {
      await commands.emulateMedia({ reducedMotion });
      expect(window.matchMedia('(prefers-reduced-motion: reduce)').matches).toBe(reducedMotion === 'reduce');
      expect(getComputedStyle(pulse.element()).animationDuration).toBe('1.4s');
      expect(pulse.element().getAnimations().map(({ playState }) => playState)).toEqual(['running']);
    }
  });

  test('counts its running time by the wall clock, and again as the page comes back into view, a page that lived through a suspend among them', async () => {
    vi.useFakeTimers({ toFake: ['Date', 'setInterval', 'clearInterval'], now: Date.parse(STARTED) + 10_000 });
    const screen = await mount(<Live since={STARTED} scope="timeline.work" />);
    const running = screen.getByTestId('timeline.work.running');
    await expect.element(running).toHaveTextContent('0m');

    // The wall clock moves on while no timer runs and the monotonic clock stands, as across a phone's suspend.
    vi.setSystemTime(Date.parse(STARTED) + 20 * MINUTE + 10_000);
    await screen.rerender(<Live since={STARTED} scope="timeline.work" />);
    // Read at once: a look that fails runs the fake clock on.
    expect(running.element().textContent).toBe('0m');
    document.dispatchEvent(new Event('visibilitychange'));
    await expect.element(running).toHaveTextContent('20m');
    await expect.element(running).toHaveAccessibleName('Running for 20m');
  });
});
