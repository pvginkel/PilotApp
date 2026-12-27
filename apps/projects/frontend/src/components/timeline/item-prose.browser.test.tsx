/**
 * A prose heading's space above it in a text drawn in parts (A7): it keeps it wherever it falls, a
 * heading that opens a later part included, after a prose part, a block or an item's ask, and the
 * text's first part alone starts flush. A heading's size and weight are markdown.browser.test.tsx's.
 */

import { expect, test } from 'vitest';
import type { Locator } from 'vitest/browser';
import type { BodyPart } from '@/hooks/use-timeline';
import { classesIn, documentIn, inline, PITCH, section, VAN } from '@/testing/document';
import { boxOfItem } from '@/testing/item-box';
import { headingOf } from '@/testing/prose';
import { documentOf, sheetOf } from '@/testing/sheet';
import { block, item, option, prose } from '@/testing/timeline';

/** A heading that opens its part of a text: whether that part is the text's first, and how far it stands under the part before it, or under its own part's top. */
function headingAt(within: Locator, name: string) {
  const heading = within.getByRole('heading', { name }).element();
  const part = heading.parentElement!;
  // A part alone in a box of its own stands where its box does.
  let box = part;
  while (box.parentElement!.children.length === 1) box = box.parentElement!;
  const before = box.previousElementSibling;
  const { size, above, opens } = headingOf(heading);
  const { top } = heading.getBoundingClientRect();
  return { size, above, opens, first: before === null, gap: before === null ? top - part.getBoundingClientRect().top : top - before.getBoundingClientRect().bottom };
}

const TENT = block({ options: [option('Dome'), option('Tunnel')] });
/** Each block's section a part of its own. */
const PARTS: BodyPart[] = [
  prose('## Start\n\nWe leave on Friday.'),
  ...section('Which tent?', TENT, 'The dome is lighter.'),
  prose('### After the block\n\nWe pack on Thursday.', 'D1'),
  ...section('How many nights?', { ...PITCH, default: null }),
];

test.each([
  { where: 'inline', draw: async () => (await boxOfItem(inline({ body: PARTS }))).root },
  { where: 'in the document’s tab', draw: async () => (await sheetOf({ data: documentOf({ body: PARTS }) })).root },
])('a heading that opens a later part of a document keeps its space above, after a prose part and after a block, $where; the first part starts flush', async ({ draw }) => {
  const { text } = documentIn(await draw());
  expect(classesIn(text)).toEqual(['prose', 'prose', 'block open', 'prose', 'prose', 'block open']);
  expect(headingAt(text, 'Start')).toMatchObject({ opens: true, first: true, above: 0, gap: 0 });

  const tent = headingAt(text, 'Which tent?');
  expect(tent).toMatchObject({ opens: true, first: false });
  expect(tent.above).toBeCloseTo(1.4 * tent.size, 1);
  expect(tent.gap).toBeGreaterThanOrEqual(tent.above - 0.5);

  const after = headingAt(text, 'After the block');
  expect(after).toMatchObject({ opens: true, first: false });
  expect(after.above).toBeCloseTo(1.2 * after.size, 1);
  expect(after.gap).toBeGreaterThanOrEqual(after.above - 0.5);
});

test('a heading that opens an item’s text after its ask keeps its space above', async () => {
  const body: BodyPart[] = [prose('Plug the lamp in.'), { type: 'block', block: VAN }, prose('## Afterwards\n\nTell me what it says.')];
  const { root } = await boxOfItem(item({ kind: 'action', title: 'Light the hall', body }));
  const afterwards = headingAt(root, 'Afterwards');
  expect(afterwards).toMatchObject({ opens: true, first: false });
  expect(afterwards.above).toBeCloseTo(1.4 * afterwards.size, 1);
  expect(afterwards.gap).toBeGreaterThanOrEqual(afterwards.above - 0.5);
});
