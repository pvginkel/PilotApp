/** How an attachment's body is shown, by the type it was stored with (F28.5). */

import { expect, test } from 'vitest';
import { viewOf } from '@/components/overlay/attachment-view';

test.each([
  ['text/markdown', 'markdown'],
  ['image/png', 'image'],
  ['image/svg+xml', 'svg'],
  ['text/plain; charset=utf-8', 'text'],
  // An HTML page is shown as no text: it downloads.
  ['text/html', 'file'],
])('an attachment stored as %s is shown as %s', (contentType, view) => {
  expect(viewOf(contentType)).toBe(view);
});
