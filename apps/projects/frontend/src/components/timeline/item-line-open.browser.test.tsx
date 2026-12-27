/** Open at the end of a done document's line (F13.3): a link named so to the document as it was done. */

import { expect, test } from 'vitest';
import { lineOf } from '@/testing/item-line';
import { ADA, AT_PROJECT } from '@/testing/on-timeline';
import { done, item, prose } from '@/testing/timeline';

test('a done document’s Open is a link to its document, which a click opens', async () => {
  const notes = item({ kind: 'document', title: 'Packing notes', body: [prose('We leave on Friday.')], done: done({ cause: 'marked', by: ADA }) });
  const at = await lineOf(notes);
  const address = `${AT_PROJECT}/documents/${notes.id}`;

  await expect.element(at.open).toHaveAttribute('aria-label', 'Open');
  await expect.element(at.open).toHaveAttribute('href', address);
  await at.line.hover();
  await at.open.click();
  await expect.element(at.address).toHaveTextContent(address);
});
