/**
 * A person's words in the chat (person-message.tsx): Markdown, as a reply's are, a single line break
 * kept and words in angle brackets as typed (F186.2), their links on the bubble, a long word wrapping
 * inside it on a phone; and an old message's quotes (F39.3), one it opens with over it and one inside
 * it a chip. What a quote's press goes to is tests/timeline/quotes.spec.ts's, and what a link of
 * Pilot's own is drawn as shared/reference.browser.test.tsx's.
 */

import { expect, test, vi } from 'vitest';
import { page } from 'vitest/browser';
import { chatPeople } from '@/components/chat/people';
import { PersonMessage } from '@/components/chat/person-message';
import { QuoteButton } from '@/components/chat/quote-chip';
import { linker } from '@/lib/links';
import type { QuoteRef } from '@/lib/chat/quotes';
import { boxOf, textsOf } from 'pilot-ui/testing/boxes';
import { STARTED, Transcript } from '@/testing/chat';
import { mount } from '@/testing/mount';

const PEOPLE = chatPeople({ handle: 'ada', name: 'Ada Example', initials: 'AE', avatar_slot: 1 }, []);
const TICKETS = linker({ ticket_id_pattern: '[A-Z]+-\\d+', ticket_url_template: 'https://tracker.example.com/issue/{id}', environment_link_base_url: null, environments: [] });

/** Ada's message in the chat, the column `width` wide. */
const saying = (message: string, width?: string) =>
  mount(
    <Transcript width={width}>
      <PersonMessage record={{ message, author: 'ada', at: STARTED }} fresh={false} people={PEOPLE} />
    </Transcript>,
    { link: TICKETS },
  );

const LONG = `https://example.com/${'a'.repeat(120)}`;
const WORDS = [
  'The **dome** or the tunnel?',
  'Which is lighter:',
  '',
  '- the dome, P-12',
  '- the tunnel, from pvginkel/Example',
  '',
  'Run `pilot.py plan task add` with <task id>, as [the guide](https://example.com/guide) says.',
  '',
  '<branch>',
  'on a line of its own',
  '',
  `The list: ${LONG}`,
].join('\n');

test.each([
  { where: 'off a phone', viewport: null, width: undefined },
  { where: 'on a phone', viewport: [390, 844] as const, width: '100%' },
])('a person’s words are Markdown, a single line break kept, words in angle brackets as typed, ticket ids and repos linked and every link underlined, a long word wrapping inside the bubble, $where', async ({ viewport, width }) => {
  if (viewport !== null) await page.viewport(...viewport);
  const screen = await saying(WORDS, width);
  const message = screen.getByTestId('chat.person.text');
  const paragraphs = message.css('p');
  const innerText = (index: number) => (paragraphs.nth(index).element() as HTMLElement).innerText;
  await expect.element(message.css('strong')).toHaveTextContent('dome');
  // Markdown would join the two lines.
  await expect.element(paragraphs.first().css('br')).toHaveLength(1);
  expect(innerText(0)).toBe('The dome or the tunnel?\nWhich is lighter:');
  expect(textsOf(message.css('li'))).toEqual(['the dome, P-12', 'the tunnel, from pvginkel/Example']);
  await expect.element(message.css('code')).toHaveTextContent('pilot.py plan task add');
  // A line of words in angle brackets too, its line break kept.
  await expect.element(paragraphs.nth(1)).toHaveTextContent('Run pilot.py plan task add with <task id>, as the guide says.');
  expect(innerText(2)).toBe('<branch>\non a line of its own');

  const link = (name: string) => message.getByRole('link', { name });
  await expect.element(link('P-12')).toHaveAttribute('href', 'https://tracker.example.com/issue/P-12');
  await expect.element(link('pvginkel/Example')).toHaveAttribute('href', 'https://github.com/pvginkel/Example');
  await expect.element(link('the guide')).toHaveAttribute('target', '_blank');
  for (const name of ['P-12', 'the guide']) expect(getComputedStyle(link(name).element()).textDecorationLine).toBe('underline');

  const [column, bubble, wrapped] = [screen.getByTestId('chat.body'), message, link(LONG)].map(boxOf);
  expect(column.width).toBeCloseTo(viewport?.[0] ?? 420, 0);
  // A bubble a word made wider than its column would stick out at its left.
  expect(bubble.left).toBeGreaterThanOrEqual(column.left);
  expect(bubble.right).toBeLessThanOrEqual(column.right);
  expect(wrapped.right).toBeLessThanOrEqual(bubble.right);
});

test('a quote an old message opens with stands over it, one inside it is a chip where it stands; its words are Markdown still, and a tag that names no quote as typed', async () => {
  const words = [
    '<quoted_item id="i-1">Packing</quoted_item id="i-1">',
    'Is *this* still open, or settled in',
    '<quoted_block id="i-1/D1">Which tent?</quoted_block id="i-1/D1">?',
    '<quoted_path path="notes.md">Notes</quoted_path path="notes.md">',
  ].join(' ');
  const screen = await saying(words);
  const message = screen.getByTestId('chat.person.text');
  const quotes = screen.getByTestId('chat.quote');
  expect(textsOf(quotes)).toEqual(['Packing', 'Which tent?']);
  expect(quotes.elements().map((quote) => quote.getAttribute('data-quote'))).toEqual(['item i-1', 'block i-1/D1']);
  await expect.element(message).toHaveTextContent('Is this still open, or settled in Which tent?? <quoted_path path="notes.md">Notes</quoted_path path="notes.md">');
  await expect.element(message.css('em')).toHaveTextContent('this');
  expect(textsOf(message.getByTestId('chat.quote'))).toEqual(['Which tent?']);
  expect(boxOf(quotes.first()).bottom).toBeLessThanOrEqual(boxOf(message).top);
});

test('a press on a quote goes to what it quotes', async () => {
  const onOpen = vi.fn();
  const quotes: QuoteRef[] = [
    { kind: 'item', id: 'i-1', label: 'Packing' },
    { kind: 'block', id: 'i-1/D1', label: 'Which tent?' },
  ];
  const screen = await mount(
    quotes.map((quote) => (
      <QuoteButton key={quote.id} quote={quote} className="" pressed="" onOpen={onOpen}>
        {quote.label}
      </QuoteButton>
    )),
  );
  for (const { label } of quotes) await screen.getByRole('button', { name: label }).click();
  expect(onOpen.mock.calls).toEqual(quotes.map((quote) => [quote]));
});
