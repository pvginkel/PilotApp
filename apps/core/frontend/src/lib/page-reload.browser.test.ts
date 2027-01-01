/** For which versions the whole page is loaded again (page-reload.ts), by what the browser's tab remembers of the last ones. */

import { expect, test, vi } from 'vitest';
import { pageReloadBy } from '@/lib/page-reload';

/** The page as it is opened, in the one tab. */
function opened() {
  const load = vi.fn();
  return { ...pageReloadBy(load), load };
}

test('a reload is owed for a version that the page doesn’t fit, once, whatever comes then', () => {
  const first = opened();
  expect(first.isOwed.read()).toBe(false);
  expect(first.owe('/ui/harbour', '2')).toBe(true);
  expect(first.isOwed.read()).toBe(true);
  // Each attempt of the app's says so again, while the reload is held back.
  expect(first.owe('/ui/harbour', '2')).toBe(true);
  first.reload();
  expect(first.load).toHaveBeenCalledOnce();

  const second = opened();
  expect(second.owe('/ui/harbour', '2')).toBe(false);
  expect(second.isOwed.read()).toBe(false);
  // Another version, and another page's, are others.
  expect(second.owe('/ui/harbour', '3')).toBe(true);
  expect(second.owe('/', 'a1b2c3')).toBe(true);
  second.reload();

  const third = opened();
  expect([third.owe('/ui/harbour', '3'), third.owe('/', 'a1b2c3')]).toEqual([false, false]);
  expect(third.isOwed.read()).toBe(false);
});

test('it is owed no more once the page fits, and again for the same version later on', () => {
  const first = opened();
  first.owe('/ui/harbour', '2');
  first.owe('/', 'a1b2c3');
  first.settle('/ui/harbour');
  expect(first.isOwed.read()).toBe(true);
  first.settle('/');
  expect(first.isOwed.read()).toBe(false);

  first.owe('/', 'a1b2c3');
  first.reload();
  const second = opened();
  second.settle('/');
  expect(second.owe('/', 'a1b2c3')).toBe(true);
});

test('one that was owed for a newer version isn’t where the page server has the one again that a reload was done for', () => {
  const first = opened();
  first.owe('/', 'a1b2c3');
  first.reload();
  const second = opened();
  expect(second.owe('/', 'd4e5f6')).toBe(true);
  expect(second.owe('/', 'a1b2c3')).toBe(false);
  expect(second.isOwed.read()).toBe(false);
});
