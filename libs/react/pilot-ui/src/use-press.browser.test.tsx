/** The page's one press that writes (use-press.ts; F148): while one waits, another anywhere on the page does nothing. */

import { expect, onTestFinished, test, vi } from 'vitest';
import { render } from 'vitest-browser-react';
import { held } from './testing/held';
import { sharePresses, usePress } from './use-press';

/** A button of its own press, disabled while its own waits, whose answers go into `answers`. */
function Read({ name, write, answers }: { name: string; write: () => Promise<void>; answers: unknown[] }) {
  const press = usePress();
  return (
    <button type="button" className="btn" disabled={press.held !== null} onClick={() => answers.push(press.run(write, name))}>
      {name}
    </button>
  );
}

test('takes one press that writes at a time: another while one waits does nothing', async () => {
  const answers: unknown[] = [];
  const waiting = held();
  const [first, second] = [vi.fn(() => waiting.promise), vi.fn(() => Promise.resolve())];
  const screen = await render(
    <>
      <Read name="First" write={first} answers={answers} />
      <Read name="Second" write={second} answers={answers} />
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

test('takes none while one is under way in another page, and tells the others of its own', async () => {
  let elsewhere = true;
  const told: boolean[] = [];
  sharePresses({ elsewhere: () => elsewhere, tell: (underWay) => told.push(underWay) });
  onTestFinished(() => sharePresses({ elsewhere: () => false, tell: () => {} }));
  const answers: unknown[] = [];
  const waiting = held();
  const write = vi.fn(() => waiting.promise);
  const screen = await render(<Read name="Sail" write={write} answers={answers} />);
  const button = screen.getByRole('button');

  await button.click();
  await expect.element(button).toBeEnabled();
  expect([write.mock.calls.length, answers, told]).toEqual([0, [null], []]);

  elsewhere = false;
  await button.click();
  await expect.element(button).toBeDisabled();
  expect([write.mock.calls.length, told]).toEqual([1, [true]]);
  waiting.reject(new Error('No wind'));
  await expect.element(button).toBeEnabled();
  expect(told).toEqual([true, false]);
  await expect(answers[1]).rejects.toThrow('No wind');
});
