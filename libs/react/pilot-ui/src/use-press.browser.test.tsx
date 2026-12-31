/** The page's one press that writes (use-press.ts; F148): while one waits, another anywhere on the page does nothing. */

import { expect, test, vi } from 'vitest';
import { render } from 'vitest-browser-react';
import { held } from './testing/held';
import { usePress } from './use-press';

test('takes one press that writes at a time: another while one waits does nothing', async () => {
  const answers: unknown[] = [];
  /** A button of its own press, disabled while its own waits. */
  function Read({ name, write }: { name: string; write: () => Promise<void> }) {
    const press = usePress();
    return (
      <button type="button" className="btn" disabled={press.held !== null} onClick={() => answers.push(press.run(write, name))}>
        {name}
      </button>
    );
  }
  const waiting = held();
  const [first, second] = [vi.fn(() => waiting.promise), vi.fn(() => Promise.resolve())];
  const screen = await render(
    <>
      <Read name="First" write={first} />
      <Read name="Second" write={second} />
    </>,
  );
  const button = (name: string) => screen.getByRole('button', { name });

  await button('First').click();
  await expect.element(button('First')).toBeDisabled();
  await button('Second').click();
  await expect.element(button('Second')).toBeEnabled();
  expect(second).not.toHaveBeenCalled();
  expect(answers).toEqual([expect.any(Promise), null]);

  waiting.resolve();
  await expect.element(button('First')).toBeEnabled();
  expect(first).toHaveBeenCalledOnce();
  expect(second).not.toHaveBeenCalled();
  await button('Second').click();
  await expect.poll(() => second).toHaveBeenCalledOnce();
  await expect.element(button('Second')).toBeEnabled();
});
