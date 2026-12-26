/**
 * Which tags of a text are quotes (F39.3), and one while its text streams in (F40.4). What is no quote
 * shows as written, quotes.browser.test.tsx's; the chip's press is tests/timeline/quotes.spec.ts's.
 */

import { expect, test } from 'vitest';
import { hungAt } from '@/hooks/use-timeline';
import type { ChatFrame } from '@/lib/chat/records';
import { cutOpenQuote, parseQuoteHref, quotesToLinks } from '@/lib/chat/quotes';
import { initialStreamState, streamReducer } from '@/lib/chat/stream-state';
import { recordsOf, said } from '@/testing/chat-lines';
import { attachment, item, work } from '@/testing/timeline';

const PATH = 'attachments/2/day1/tent.md';
const QUOTE = `<quoted_path path="${PATH}">The tent</quoted_path path="${PATH}">`;

/** What each link of a text's Markdown quotes. */
const quotesIn = (text: string) => [...quotesToLinks(text).markdown.matchAll(/\((pilot-quote:.*?)\)/g)].map(([, link]) => parseQuoteHref(link!));

test('an item’s tag and a block’s are quotes, and none in a code span or a fence, or behind a backslash escape', () => {
  const item = '<quoted_item id="i-1">Which tent?</quoted_item id="i-1">';
  const block = '<quoted_block id="i-2/D1">The tent to take</quoted_block id="i-2/D1">';
  const written = `In a span: \`${item}\`\n\n\`\`\`\n${block}\n\`\`\`\n\nEscaped: \\${item}\n`;
  const text = `See ${item} and ${block}.\n\n${written}`;
  expect(quotesToLinks(text).markdown).toBe(`See [Which tent?](pilot-quote:item/i-1) and [The tent to take](pilot-quote:block/i-2%2FD1).\n\n${written}`);
  expect(quotesIn(text)).toMatchObject([
    { kind: 'item', id: 'i-1' },
    { kind: 'block', id: 'i-2/D1' },
  ]);
});

test('a tag by the path of the handbook, the journal, the project document or an attachment is a quote, and none by any other path', () => {
  const tag = (path: string) => `<quoted_path path="${path}">The file</quoted_path path="${path}">`;
  const known = ['handbook.md', 'journal.md', 'project.md', 'attachments/1/tent-notes.md'];
  expect(quotesIn(known.map(tag).join(' and '))).toMatchObject(known.map((id) => ({ kind: 'path', id })));
  for (const other of ['notes.md', '../handbook.md', 'journals.md']) expect(quotesToLinks(tag(other)).markdown, other).toBe(tag(other));
});

test('nothing of a quote’s tag shows while it streams in, wherever it is cut, and the chip’s link once it has closed', () => {
  const whole = `The sketch: ${QUOTE}`;
  for (let length = 'The sketch: <'.length; length < whole.length; length += 1) expect(cutOpenQuote(whole.slice(0, length)), whole.slice(0, length)).toBe('The sketch: ');
  expect(cutOpenQuote(`${whole} shows it.`)).toBe(`${whole} shows it.`);
  expect(quotesToLinks(`${whole} shows it.`).markdown).toBe(`The sketch: [The tent](pilot-quote:path/${encodeURIComponent(PATH)}) shows it.`);
});

test('the reply that streams in holds what came of the text, and is gone at its record', () => {
  const frames: ChatFrame[] = [
    { type: 'partial', line: { type: 'stream_event', event: { type: 'content_block_start', index: 0, content_block: { type: 'text' } } } },
    ...[QUOTE.slice(0, 50), `${QUOTE.slice(50)} shows it.`].map(
      (text): ChatFrame => ({ type: 'partial', line: { type: 'stream_event', event: { type: 'content_block_delta', index: 0, delta: { type: 'text_delta', text } } } }),
    ),
    { type: 'record', record: recordsOf(said(`${QUOTE} shows it.`))[0]! },
  ];
  const held: (string | undefined)[] = [];
  let state = initialStreamState;
  for (const frame of frames) {
    state = streamReducer(state, { type: 'frame', frame, now: 0 });
    held.push(state.phantom?.text);
  }
  expect(held).toEqual(['', QUOTE.slice(0, 50), `${QUOTE} shows it.`, undefined]);
  expect(state.records).toHaveLength(1);
});

test('the chip of an attachment that came in a folder names it by its path', () => {
  const link = /\((.*?)\)/.exec(quotesToLinks(QUOTE).markdown)![1]!;
  expect(parseQuoteHref(link)).toMatchObject({ kind: 'path', id: PATH });

  const sketch = (filename: string) => ({ ...attachment(filename), filename, batch: 2 });
  const surveyed = item({ kind: 'work', form: 'work', work: work(), attachments: [sketch('route.md'), sketch('day1/tent.md')] });
  const timeline = { items: [surveyed], conversations: [], unhung_attachments: [], archive_question: null, finished_at: null, ready_after: null };
  expect(hungAt(timeline, PATH)).toEqual({ item: surveyed, attachment: surveyed.attachments[1] });
  expect(hungAt(timeline, 'attachments/1/day1/tent.md')).toBeUndefined();
});
