/**
 * A message a person sent, as it stands in the project's chat (project-chat.tsx, use-stand-ins.ts;
 * R21): at the chat's end from its Send, until its own record takes its place, whether that comes
 * before the server's answer to the send or after, shown once throughout and with no fade; and the
 * chat back at its end with it, wherever the reader had scrolled. The same on the real stack, for the
 * message that opens the chat, is tests/chat/composer.spec.ts's.
 */

import { expect, onTestFinished, test } from 'vitest';
import { userEvent } from 'vitest/browser';
import { scrolled, textsOf } from 'pilot-ui/testing/boxes';
import { ended, recordsOf, said, sent, STARTED } from '@/testing/chat-lines';
import { stopClock } from 'pilot-ui/testing/clock';
import { held } from 'pilot-ui/testing/held';
import { chatOf, projectChat } from '@/testing/project-chat';

/** How many messages of a person's the page shows, and how many of them stand in for their record, now and after each change of either from the call on. */
function watched(): [number, number][] {
  const shown: [number, number][] = [];
  const look = () => {
    const messages = document.querySelectorAll('[data-testid="chat.person"]').length;
    const standIns = document.querySelectorAll('[data-testid="chat.person"][data-stand-in]').length;
    const last = shown.at(-1);
    if (last === undefined || last[0] !== messages || last[1] !== standIns) shown.push([messages, standIns]);
  };
  look();
  const observer = new MutationObserver(look);
  observer.observe(document.body, { subtree: true, childList: true, attributes: true, attributeFilter: ['data-stand-in'] });
  onTestFinished(() => observer.disconnect());
  return shown;
}

/** One message, then its record in its place. */
const ONCE = [
  [1, 0],
  [2, 1],
  [2, 0],
];

test('stands at the chat’s end from its Send, after Pilot’s last reply, and its record takes its place with no fade ahead of the server’s answer to the send, shown once throughout; the words typed meanwhile stand in the field, kept in the browser after the ones on their way, and Send waits', async () => {
  stopClock(STARTED);
  const kept = () => JSON.parse(localStorage.getItem('pilot.unsent') ?? '{}') as Record<string, string>;
  const route = [sent('Plan the route.', 1, 'ada'), said('By the lake.'), ended()];
  const write = held();
  const { screen, project, messages, field, send, redraw } = await projectChat({ chats: [chatOf('route', recordsOf(...route))], send: () => write.promise.then(() => true) });
  const [persons, days] = [screen.getByTestId('chat.person'), screen.getByTestId('chat.day')];
  const words = () => (field.element() as HTMLElement).innerText;
  const shown = watched();

  await field.fill('And the tent?');
  await send.click();
  expect(textsOf(messages)).toEqual(['Plan the route.', 'And the tent?']);
  expect(screen.getByTestId('chat').element().lastElementChild).toBe(persons.last().element());
  expect(words()).toBe('');
  await userEvent.keyboard('And the stove?');
  await expect.element(send).toBeDisabled();
  expect(kept()).toEqual({ [`chat/${project}`]: 'And the tent?\nAnd the stove?' });

  // The record comes live, on the chat's stream, the send still on its way.
  await redraw({ chats: [chatOf('route', recordsOf(...route, sent('And the tent?', 2, 'ada')), { stream: { liveFrom: 4 } })] });
  await expect.element(persons.last()).toHaveAttribute('data-seq', '4');
  await expect.element(persons.last()).not.toHaveClass('animate-fade-in');
  await expect.element(days).toHaveLength(1);
  await expect.element(send).toBeDisabled();
  expect(words()).toBe('And the stove?');

  write.resolve();
  await expect.element(send).toBeEnabled();
  expect(words()).toBe('And the stove?');
  await expect.element(field).toHaveFocus();
  expect(kept()).toEqual({ [`chat/${project}`]: 'And the stove?' });
  expect(textsOf(messages)).toEqual(['Plan the route.', 'And the tent?']);
  expect(shown).toEqual(ONCE);
});

test('in the same words as one before it stands in until its own record comes, never on the first’s', async () => {
  stopClock(STARTED);
  const first = [sent('Which stove?', 1, 'ada'), said('The gas one.'), ended()];
  const { messages, field, send, redraw } = await projectChat({ chats: [chatOf('stove', recordsOf(...first))], send: () => Promise.resolve(true) });
  const shown = watched();
  await field.fill('Which stove?');
  await send.click();
  expect(textsOf(messages)).toEqual(['Which stove?', 'Which stove?']);
  await expect.poll(() => shown.at(-1)).toEqual([2, 1]);
  await redraw({ chats: [chatOf('stove', recordsOf(...first, sent('Which stove?', 2, 'ada')))] });
  await expect.poll(() => shown).toEqual(ONCE);
});

test('takes the chat back to its end, where the reader had scrolled up', async () => {
  const long = Array.from({ length: 40 }, (_, index) => `Stage ${index + 1}, by the lake.`).join('\n\n');
  const route = recordsOf(sent('Plan the route.', 1, 'ada'), said(long), ended());
  const { body, messages, field, send } = await projectChat({ chats: [chatOf('route', route)], send: () => Promise.resolve(true) });
  const toEnd = () => scrolled(body).furthest - scrolled(body).top;
  await expect.poll(() => scrolled(body).top).toBeGreaterThan(700);
  expect(toEnd()).toBeLessThan(2);
  await userEvent.wheel(body, { delta: { y: -600 } });
  await expect.poll(toEnd).toBeGreaterThan(500);

  await field.fill('And the tent?');
  expect(toEnd()).toBeGreaterThan(500);
  await send.click();
  expect(textsOf(messages)).toEqual(['Plan the route.', 'And the tent?']);
  await expect.poll(toEnd).toBeLessThan(2);
  await expect.element(messages.last()).toBeInViewport();
});
