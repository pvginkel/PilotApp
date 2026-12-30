/** What a text shows of its quote tags (F39.3): each quote's chip, and a tag that is none as it is written; which are quotes is quotes.test.ts's. */

import { expect, test } from 'vitest';
import { Markdown } from '@/components/shared/markdown';
import { textsOf } from 'pilot-ui/testing/boxes';
import { mount } from '@/testing/mount';

const ITEM = '<quoted_item id="i-1">Which tent?</quoted_item id="i-1">';
const BLOCK = '<quoted_block id="i-2/D1">The tent to take</quoted_block id="i-2/D1">';
const NOTES = '<quoted_path path="notes.md">Notes</quoted_path path="notes.md">';

test('a quote is a chip, and a tag in a code span or a fence, behind a backslash escape or by the path of any other file shows as written', async () => {
  const screen = await mount(<Markdown text={`See ${ITEM} and ${BLOCK}.\n\nIn a span: \`${ITEM}\`\n\n\`\`\`\n${BLOCK}\n\`\`\`\n\nEscaped: \\${ITEM}\n\nBy a path: ${NOTES}\n`} />);
  const chips = screen.getByTestId('chat.quote');

  expect(textsOf(chips)).toEqual(['Which tent?', 'The tent to take']);
  expect(chips.elements().map((chip) => chip.getAttribute('data-quote'))).toEqual(['item i-1', 'block i-2/D1']);
  expect(textsOf(screen.css('code')).map((code) => code!.trim())).toEqual([ITEM, BLOCK]);
  expect(textsOf(screen.css('p'))).toEqual(expect.arrayContaining([`Escaped: ${ITEM}`, `By a path: ${NOTES}`]));
  expect(screen.container.textContent).not.toContain('pilot-quote');
});
