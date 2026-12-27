/** What the browser remembers (F133), written by two tabs of it: each writes only what it changed. */

import { expect, test } from 'vitest';
import { rememberInBrowser } from '@/lib/browser-state';

const stored = () => JSON.parse(localStorage.getItem('pilot')!) as { theme: string; project: string };

test('a theme chosen in one tab stays when another tab switches projects', () => {
  rememberInBrowser({ theme: 'light', project: 'camping' });
  // The other tab's writing, which this page's memory does not have.
  localStorage.setItem('pilot', JSON.stringify({ ...stored(), theme: 'dark' }));

  rememberInBrowser({ project: 'canoeing' });
  expect(stored()).toMatchObject({ theme: 'dark', project: 'canoeing' });
});
