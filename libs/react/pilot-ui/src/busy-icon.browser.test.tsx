/** A busy button's icon (F148): its own for a third of a second, then the spinner until the press ends. That it turns under reduced motion too is motion.browser.test.tsx's. */

import { expect, test } from 'vitest';
import { render } from 'vitest-browser-react';
import { BusyIcon } from './busy-icon';
import { advance, stopClock } from './testing/clock';

test('the icon stands for 333 ms, then the spinner, and comes back as the press ends, whether it waited so long or not', async () => {
  stopClock();
  const ui = (busy: boolean) => <BusyIcon busy={busy}>icon</BusyIcon>;
  const screen = await render(ui(false));
  const shows = () => (screen.css('.spinner').query() === null ? screen.container.textContent : 'spinner');
  expect(shows()).toBe('icon');

  await screen.rerender(ui(true));
  await advance(332);
  expect(shows()).toBe('icon');
  await advance(1);
  expect(shows()).toBe('spinner');
  await screen.rerender(ui(false));
  expect(shows()).toBe('icon');

  // The next press waits as long again.
  await screen.rerender(ui(true));
  await advance(200);
  expect(shows()).toBe('icon');
  await screen.rerender(ui(false));
  await advance(200);
  expect(shows()).toBe('icon');
});

test('a button with no icon has the spinner alone, and one that starts Pilot’s work the spinner in place of icon and mark', async () => {
  stopClock();
  const screen = await render(
    <>
      <p data-testid="bare">
        <BusyIcon busy />
      </p>
      <p data-testid="starts">
        <BusyIcon busy starts>
          icon
        </BusyIcon>
      </p>
    </>,
  );
  const [bare, starts] = ['bare', 'starts'].map((name) => screen.getByTestId(name));
  expect(bare.element().childElementCount).toBe(0);
  expect(starts.css('.job-glyph').query()).not.toBeNull();
  await advance(333);
  for (const each of [bare, starts]) expect(each.element().innerHTML).toMatch(/^<svg[^>]* class="[^"]*icon spinner animate-spin"[^>]*>.*<\/svg>$/);
});
