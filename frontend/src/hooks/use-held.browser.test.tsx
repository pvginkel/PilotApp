/** A line's text held for a moment (use-held.ts), at the one place its uses' own tests cannot reach: a wait that ends while the next text waits to be drawn. What it holds otherwise is reply-steps.browser.test.tsx's, on a run's line. */

import { afterEach, expect, test, vi } from 'vitest';
import { useState } from 'react';
import { useHeld } from '@/hooks/use-held';
import { advance } from '@/testing/clock';
import { mount } from '@/testing/mount';

/** `useHeld`'s `HOLD_MS`. */
const HOLD = 200;

afterEach(() => {
  vi.useRealTimers();
});

test('moves on from a wait that ends between a text’s arrival and its drawing: the text drawn before it shows, and the arrival’s after a wait of its own', async () => {
  vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
  let arrive!: (text: string) => void;
  function Line() {
    const [text, setText] = useState('List the files');
    arrive = setText;
    return (
      <>
        <p data-testid="line">{useHeld(text, text)}</p>
        <p data-testid="now">{text}</p>
      </>
    );
  }
  const screen = await mount(<Line />);
  /** What the line shows, and the text drawn beside it, held by nothing. */
  const drawn = () => [screen.getByTestId('line'), screen.getByTestId('now')].map((each) => each.element().textContent);

  arrive('Searching for “cue”');
  // Drawn, which starts the wait.
  await advance(0);
  await advance(HOLD - 1);
  expect(drawn()).toEqual(['List the files', 'Searching for “cue”']);

  // It arrives and the wait ends before React draws either.
  arrive('Read a file');
  expect(drawn()).toEqual(['List the files', 'Searching for “cue”']);
  await advance(1);
  expect(drawn()).toEqual(['Searching for “cue”', 'Read a file']);
  await advance(HOLD - 1);
  expect(drawn()).toEqual(['Searching for “cue”', 'Read a file']);
  await advance(1);
  expect(drawn()).toEqual(['Read a file', 'Read a file']);
});
