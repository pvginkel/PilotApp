/**
 * *In the chat* (F42.3): on an answer given in the chat, in its block's head and after a one-ask
 * item's answer in its done line, kept whole however the answer is cut, a button to the message that
 * gave it, quoting nothing. On a phone a block's head keeps its icon alone, as Answered's, so that
 * Discuss stays in the head (F98.3). Where the chat then goes is project-chat-gone-to.browser.test.tsx's.
 */

import { expect, test, vi } from 'vitest';
import { page } from 'vitest/browser';
import { InChatContext, type ChatPlace } from '@/hooks/use-in-chat';
import type { TimelineItem } from '@/hooks/use-timeline';
import { boxOf } from 'pilot-ui/testing/boxes';
import { inline, section } from '@/testing/document';
import { blockIn } from '@/testing/item-box';
import { drawn } from '@/testing/item-line';
import { mount } from '@/testing/mount';
import { ADA, OnTimeline } from '@/testing/on-timeline';
import { block, done, item, option, prose } from '@/testing/timeline';

/** A phone's zoom until a size is picked, 107 % (pilot-ui's size.ts): a length of the page's in the window's pixels. */
const PHONE_ZOOM = 32 / 30;
const AT = '2026-10-20T09:20:00Z';
const PLACE: ChatPlace = { chat: '00000000-0000-4000-8000-0000000000d1', seq: 2 };
/** A block's own link, which its Discuss quotes. */
const linkOf = (id: string) => `https://pilot.example.com/projects/camping/items/1-packing#${id}`;

/** A document of two asks, both answered: the one in the chat, the other in the app. */
const PACKING = inline({
  title: 'Packing',
  body: [
    prose('What we take.'),
    ...section('Which stove?', block({ options: [option('Gas'), option('Spirit')], answer: 'Gas', by: ADA, at: AT, in_chat: PLACE, link: linkOf('D1') })),
    ...section('How many pegs?', block({ id: 'Q1', kind: 'question', answer: 'Twelve', by: ADA, at: AT, link: linkOf('Q1') })),
  ],
});

/** The item on its timeline, its Discuss and its *In the chat* the test's own calls. */
async function onTimeline(which: TimelineItem) {
  const [inChat, discuss] = [vi.fn<(place: ChatPlace) => void>(), vi.fn()];
  const screen = await mount(
    <InChatContext value={inChat}>
      <OnTimeline discuss={discuss}>{drawn(which)}</OnTimeline>
    </InChatContext>,
  );
  return { screen, inChat, discuss };
}

/** The document's blocks, each with its *In the chat*. */
async function packing() {
  const { screen, inChat, discuss } = await onTimeline(PACKING);
  const blockAt = (id: string) => {
    const root = screen.css(`[data-testid="timeline.block"][data-block-id="${id}"]`);
    return { ...blockIn(root), button: root.getByTestId('timeline.block.in-chat'), quote: root.getByTestId('timeline.block.discuss') };
  };
  return { stove: blockAt('D1'), pegs: blockAt('Q1'), inChat, discuss };
}

test('stands in the head of a block answered in the chat, and goes to the message that gave the answer, nothing quoted; a block answered in the app has none', async () => {
  const { stove, pegs, inChat, discuss } = await packing();
  await expect.element(stove.button).toHaveTextContent('In the chat');
  await expect.element(stove.button).toHaveAccessibleName('Go to the answer in the chat');
  await expect.element(stove.button.css('.icon')).toBeVisible();
  expect(boxOf(stove.button.css('.in-chat-label')).width).toBeGreaterThan(30);
  await expect.element(pegs.answered).toBeVisible();
  await expect.element(pegs.button).not.toBeInTheDocument();

  await stove.button.click();
  expect(inChat.mock.calls).toEqual([[PLACE]]);
  expect(discuss).not.toHaveBeenCalled();
});

test('stands after a one-ask item’s answer in its done line, whole where the answer is cut short, and goes to the message that gave it', async () => {
  const note = 'it stands up in five minutes, it is light enough to carry on the bike all the way up to the lake, the rain runs off it, and the two of us and the bags fit in it with room for the dog.';
  const tent = block({ options: [option('Dome'), option('Tunnel')], answer: 'Dome', note, by: ADA, at: AT, in_chat: PLACE });
  const { screen, inChat } = await onTimeline(item({ body: [{ type: 'block', block: tent }], done: done({ by: ADA }) }));
  const [said, button] = [screen.getByTestId('timeline.line.said'), screen.getByTestId('timeline.line.in-chat')];
  await expect.element(said).toMatchTextContent('Dome · it stands up');
  await expect.element(button).toHaveTextContent('In the chat');
  const [text, whole] = [said.css('.said-text').element(), button.element()];
  expect(text.scrollWidth).toBeGreaterThan(text.clientWidth);
  expect(whole.scrollWidth).toBeLessThanOrEqual(whole.clientWidth);
  expect(boxOf(button).right).toBeLessThanOrEqual(boxOf(said).right + 0.5);

  await button.click();
  expect(inChat.mock.calls).toEqual([[PLACE]]);
});

test('on a phone keeps its icon alone in a block’s head, as Answered does, Discuss staying in the head', async () => {
  await page.viewport(390, 844);
  const { stove } = await packing();
  for (const [part, label] of [
    [stove.button, '.in-chat-label'],
    [stove.answered, '.chip-label'],
  ] as const) {
    await expect.element(part.css('.icon')).toBeVisible();
    const { width, height } = boxOf(part.css(label));
    expect(width).toBeLessThanOrEqual(PHONE_ZOOM);
    expect(height).toBeLessThanOrEqual(PHONE_ZOOM);
  }
  await expect.element(stove.quote).toBeVisible();
  expect(boxOf(stove.quote).bottom).toBeLessThanOrEqual(boxOf(stove.head).bottom + 0.5);
});
