/** What the shell told last of one thing (told.ts), and who hears of a change. */

import { expect, test, vi } from 'vitest';
import { told } from './told';

test('It is at what was told last, and each change is heard, until the listener goes', () => {
  const shown = told(true);
  const heard = vi.fn(() => shown.read());
  const goes = shown.onChange(heard);
  expect(shown.read()).toBe(true);

  shown.tell(false);
  shown.tell(false);
  shown.tell(true);
  expect(heard.mock.results.map(({ value }) => value)).toEqual([false, true]);

  goes();
  shown.tell(false);
  expect(shown.read()).toBe(false);
  expect(heard).toHaveBeenCalledTimes(2);
});
