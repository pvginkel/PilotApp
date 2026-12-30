/** What moves, under reduced motion, where a test starts, and under no preference (D175), and what goes on moving under both (D176). */

import { expect, test } from 'vitest';
import { commands } from 'vitest/browser';
import { render } from 'vitest-browser-react';
import { BusyIcon } from './busy-icon';
import { smoothly } from './motion';
import { advance, stopClock } from './testing/clock';

const moving = () => commands.emulateMedia({ reducedMotion: 'no-preference' });

test('a transition is instant, a page’s own too, and runs under no preference', async () => {
  const screen = await render(
    <>
      <p className="transition">Tent</p>
      <p className="transition" style={{ transitionDelay: '1s' }}>
        Tent
      </p>
    </>,
  );
  const times = () => screen.getByText('Tent').elements().map((line) => getComputedStyle(line).transitionDuration);
  expect(times()).toEqual(['0s', '0s']);
  await moving();
  await expect.poll(times).toEqual(['0.15s', '0.15s']);
});

test('what fades in stands there at once, over the class that hides it until then, and fades under no preference', async () => {
  const fade = (await render(<p className="animate-fade-in opacity-0">Tent</p>)).getByText('Tent');
  await expect.element(fade).toHaveStyle({ animationDuration: '0s', opacity: '1' });
  await moving();
  await expect.element(fade).toHaveStyle({ animationDuration: '0.2s', animationName: 'fade-in' });
});

test('what slides in from above stands there at once, and slides under no preference', async () => {
  const slide = (await render(<p className="animate-toast-in">Tent</p>)).getByText('Tent');
  await expect.element(slide).toHaveStyle({ animationDuration: '0s', transform: 'none' });
  await moving();
  await expect.element(slide).toHaveStyle({ animationDuration: '0.15s', animationName: 'toast-in' });
});

test('a spinner turns under reduced motion too', async () => {
  stopClock();
  const screen = await render(<BusyIcon busy />);
  await advance(333);
  const spinner = screen.css('.spinner');
  await expect.element(spinner).toHaveStyle({ animationName: 'spin', animationDuration: '1s', animationIterationCount: 'infinite' });
});

test('a smooth scroll jumps under reduced motion, and glides under no preference', async () => {
  const screen = await render(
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
  const screen = await render(
    <button type="button" className="switch" role="switch" aria-checked="false">
      <span className="track">
        <span className="knob" />
      </span>
      Alarms
    </button>,
  );
  const knob = getComputedStyle(screen.css('.knob').element());
  expect(knob.transitionDuration).toBe('0s');
  await commands.emulateMedia({ reducedMotion: 'no-preference' });
  await expect.poll(() => knob.transitionDuration).toBe('0.15s');
});
