/** What moves, under reduced motion and under no preference (D175): a smooth scroll and the switch's knob; a flash is item.browser.test.tsx's and a run's pulse work.browser.test.tsx's. */

import { expect, test } from 'vitest';
import { commands } from 'vitest/browser';
import { smoothly } from '@/lib/motion';
import { mount } from '@/testing/mount';

test('a smooth scroll jumps under reduced motion, and glides under no preference', async () => {
  const screen = await mount(
    <div data-testid="pane" style={{ height: 200, overflowY: 'auto' }}>
      <div style={{ height: 2_000 }} />
    </div>,
  );
  const pane = screen.getByTestId('pane').element();
  /** How far it has gone in the scroll's own task: a jump is there at once, a glide not yet. */
  const scrollTo = (top: number) => {
    pane.scrollTo({ top, behavior: smoothly() });
    return pane.scrollTop;
  };

  expect(scrollTo(900)).toBe(900);

  await commands.emulateMedia({ reducedMotion: 'no-preference' });
  expect(scrollTo(0)).toBe(900);
  await expect.poll(() => pane.scrollTop).toBe(0);
});

test('the switch’s knob moves at once under reduced motion, and slides under no preference', async () => {
  const screen = await mount(
    <button type="button" className="switch" role="switch" aria-checked="false">
      <span className="track">
        <span className="knob" />
      </span>
      Auto pilot
    </button>,
  );
  const knob = getComputedStyle(screen.css('.knob').element());
  expect(knob.transitionDuration).toBe('0s');
  await commands.emulateMedia({ reducedMotion: 'no-preference' });
  await expect.poll(() => knob.transitionDuration).toBe('0.15s');
});
