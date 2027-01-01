/**
 * What the browser remembers (F133), written by two tabs of it: each writes only what it changed. What the page had
 * kept of the theme, the size and the notifications, which are the shell's now, goes with the next that it writes.
 */

import { expect, test } from 'vitest';
import { rememberInBrowser } from '@/lib/browser-state';

const stored = () => JSON.parse(localStorage.getItem('pilot')!) as Record<string, unknown>;

test('a width chosen in one tab stays when another tab switches projects', () => {
  rememberInBrowser({ listWidth: 320, project: 'camping' });
  // The other tab's writing, which this page's memory does not have.
  localStorage.setItem('pilot', JSON.stringify({ ...stored(), listWidth: 400 }));

  rememberInBrowser({ project: 'canoeing' });
  expect(stored()).toMatchObject({ listWidth: 400, project: 'canoeing' });
});

test('the theme, the size and the two fields on the notifications go from what an older page kept, and nothing else does', () => {
  localStorage.setItem('pilot', JSON.stringify({ theme: 'dark', size: 4, notificationsOffered: true, subscribedFor: 'ada', listWidth: 400 }));
  rememberInBrowser({ project: 'canoeing' });
  expect(stored()).toMatchObject({ listWidth: 400, project: 'canoeing' });
  for (const gone of ['theme', 'size', 'notificationsOffered', 'subscribedFor']) expect(stored()).not.toHaveProperty(gone);
});
