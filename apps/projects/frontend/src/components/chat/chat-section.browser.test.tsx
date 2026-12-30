/**
 * A chat as it stands in its column (chat-section.tsx; F38.2, F98.3): under its day each person's
 * message on the right over its time and their avatar, another's with their name before the time, and
 * Pilot's reply bare from the left over its time and his; what the server says while the session comes
 * up in the cue alone, and what streams in as the phantom until its record. On a phone it is the same
 * column across the window, its composer over its foot. That it streams, to every viewer, is
 * tests/chat/chat-tab/chat-tab.spec.ts's.
 */

import { expect, test } from 'vitest';
import { page } from 'vitest/browser';
import { boxOf, textsOf } from 'pilot-ui/testing/boxes';
import { ended, lineIn, recordsOf, said, sent, server } from '@/testing/chat-lines';
import { chatOf, projectChat } from '@/testing/project-chat';

const ASKED = sent('Which tent do we take?', 1, 'ada');
const LIGHTER = said('The dome is lighter.');

const titles = (avatars: Element[]) => avatars.map((avatar) => avatar.getAttribute('title'));

test('a message stands under its day over its time and its sender’s avatar, their own name left out; what the server says while the session comes up in the cue alone, the reply as it streams in, then as it was said, over its time and Pilot’s avatar', async () => {
  const starting = recordsOf(ASKED, server({ type: 'starting', text: 'Creating the session…' }));
  const chat = await projectChat({ chats: [chatOf('tent', starting, { answering: true })] });
  const part = (name: string) => chat.screen.getByTestId(`chat.${name}`);
  const [cue, phantom, ends] = [part('cue'), part('phantom'), part('answer.end')];
  expect(textsOf(chat.messages)).toEqual(['Which tent do we take?']);
  expect(textsOf(part('day'))).toEqual(['Tuesday 20 October']);
  await expect.element(part('person.name')).not.toBeInTheDocument();
  await expect.element(part('person.end').css('time')).toHaveTextContent('11:00');
  expect(titles(part('person.end').css('.avatar').elements())).toEqual(['Ada Example']);
  await expect.element(cue).toHaveTextContent('Creating the session');
  await expect.element(chat.texts).not.toBeInTheDocument();
  await expect.element(ends).not.toBeInTheDocument();

  const streaming = { index: 0, block: 'text', text: 'The dome ', deltas: [{ at: 0, t: 0 }] };
  await chat.redraw({ chats: [chatOf('tent', starting, { answering: true, stream: { phantom: streaming } })] });
  await expect.element(phantom).toHaveTextContent('The dome');
  await expect.element(cue).toHaveTextContent('Writing');

  await chat.redraw({ chats: [chatOf('tent', recordsOf(ASKED, server({ type: 'starting', text: 'Creating the session…' }), LIGHTER, ended()))] });
  expect(textsOf(chat.texts)).toEqual(['The dome is lighter.']);
  await expect.element(phantom).not.toBeInTheDocument();
  await expect.element(cue).not.toBeInTheDocument();
  await expect.element(ends).toHaveTextContent('11:00');
  expect(titles(ends.css('.avatar').elements())).toEqual(['Pilot']);
});

test('another person’s message has their name before its time, and their avatar; the viewer’s own in the same chat no name, and one day stands over them all', async () => {
  const records = recordsOf(sent('Can we go in May?', 1, 'ben'), said('May works for both of you.'), ended(), sent('Then May it is.', 2, 'ada'), lineIn(2, said('Noted.')), ended({}, 2));
  const chat = await projectChat({ chats: [chatOf('may', records)] });
  const end = chat.screen.getByTestId('chat.person.end');
  expect(textsOf(chat.messages)).toEqual(['Can we go in May?', 'Then May it is.']);
  // Each end its name, its time and its avatar's initials.
  expect(textsOf(end)).toEqual(['Ben Example11:00BE', '11:00AE']);
  expect(textsOf(chat.screen.getByTestId('chat.person.name'))).toEqual(['Ben Example']);
  expect(titles(end.css('.avatar').elements())).toEqual(['Ben Example', 'Ada Example']);
  expect(textsOf(chat.texts)).toEqual(['May works for both of you.', 'Noted.']);
  await expect.element(chat.screen.getByTestId('chat.answer.end')).toHaveLength(2);
  await expect.element(chat.screen.getByTestId('chat.day')).toHaveLength(1);
});

test.each([
  { where: 'the side panel', width: 420, viewport: null },
  { where: 'a phone', width: '100%', viewport: [390, 844] as const },
])('in $where a message stands on the right, 9 % of the column free on its left at the least, the reply bare from the left, the composer across the foot', async ({ width, viewport }) => {
  if (viewport !== null) await page.viewport(...viewport);
  const words = 'Which tent do we take, the light dome or the roomy tunnel with its porch and its vents?';
  const chat = await projectChat({ chats: [chatOf('tent', recordsOf(sent(words, 1, 'ada'), LIGHTER, ended()))], width });
  const column = boxOf(chat.body);
  expect(column.width).toBeCloseTo(viewport?.[0] ?? 420, 0);
  const [message, reply, composer] = [chat.messages, chat.texts, chat.screen.getByTestId('chat.composer')].map(boxOf);
  expect(message.left).toBeGreaterThan(column.left + column.width * 0.09);
  expect(message.right).toBeGreaterThan(column.right - 32);
  expect(reply.left).toBeLessThan(column.left + 32);
  for (const part of ['day', 'person.end', 'answer.end']) await expect.element(chat.screen.getByTestId(`chat.${part}`)).toHaveLength(1);
  // Across the column at the window's foot.
  expect(composer.left).toBeCloseTo(column.left, 0);
  expect(composer.width).toBeCloseTo(column.width, 0);
  expect(composer.bottom).toBeCloseTo(innerHeight, 0);
});
