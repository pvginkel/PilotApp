/**
 * The theme and the size that the page's person picks (look.ts): on the page at once, and kept in the browser
 * in an entry of the page's own (browser-state.ts), beside those of the apps on its origin. What a theme and a
 * size make of a page is pilot-ui's page-theme.browser.test.ts's and size.browser.test.tsx's, and what a reload
 * reads tests/look.spec.ts's.
 */

import { expect, test } from 'vitest';
import { SIZE, THEME } from '@/lib/look';

const kept = () => JSON.parse(localStorage.getItem('pilot.shell')!) as unknown;
const keep = (saved: unknown) => localStorage.setItem('pilot.shell', JSON.stringify(saved));

/** The page's own theme and zoom. */
const stands = () => [document.documentElement.dataset.theme, document.documentElement.style.getPropertyValue('--zoom')];

test('a theme and a size picked are the page’s at once, and kept', () => {
  expect(stands()).toEqual(['light', '1']);
  THEME.keep('dark');
  expect(stands()).toEqual(['dark', '1']);
  expect(kept()).toEqual({ theme: 'dark', size: null });
  SIZE.keep(4);
  expect(stands()).toEqual(['dark', '1.1']);
  expect(kept()).toEqual({ theme: 'dark', size: 4 });
});

test('a theme chosen in one tab stays when another tab picks a size', () => {
  THEME.keep('light');
  // The other tab's writing, which this page's memory does not have.
  keep({ theme: 'dark', size: null });
  SIZE.keep(0);
  expect(kept()).toEqual({ theme: 'dark', size: 0 });
});

test.each([5, -1, 1.5, '2'])('a size kept as %j is none, nor is a theme that there is not', (size) => {
  keep({ theme: 'sepia', size });
  THEME.keep('dark');
  expect(kept()).toEqual({ theme: 'dark', size: null });
  keep({ theme: 'sepia', size });
  SIZE.keep(2);
  expect(kept()).toEqual({ theme: 'system', size: 2 });
});

test('what an app keeps on the page’s origin is let be', () => {
  const theirs = { pilot: '{"theme":"dark","size":0}', 'pilot.unsent': '{"I12":"Pitch the tent"}' };
  Object.entries(theirs).forEach(([key, value]) => localStorage.setItem(key, value));
  SIZE.keep(3);
  THEME.keep('system');
  expect(kept()).toEqual({ theme: 'system', size: 3 });
  expect(stands()).toEqual(['light', String(32 / 30)]);
  expect({ ...localStorage }).toEqual({ ...theirs, 'pilot.shell': JSON.stringify(kept()) });
});
