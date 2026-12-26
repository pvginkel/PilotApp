/**
 * A new project's chat with nothing in it (F46.1, F113), in the timeline's place: "Tell Pilot what to
 * manage" and what to tell it, over the composer, whose field is one line at rest. That the plus opens
 * it is tests/projects/new-project.spec.ts's.
 */

import { expect, test } from 'vitest';
import { ChatEmptyState } from '@/components/chat/chat-empty-state';
import { Transcript } from '@/testing/chat';
import { mount } from '@/testing/mount';

const TELL_HOW =
  'A card, a handover, or the idea in your own words. Pilot drafts the project beside the chat as you talk, and nothing is created until you press Create project.';

test('A new project’s chat says “Tell Pilot what to manage” and what to tell it, its field one line at rest, as the panel beside it takes its width too', async () => {
  const chat = (width: number) => (
    <Transcript home="feed" width={width}>
      <ChatEmptyState home="feed" />
    </Transcript>
  );
  const screen = await mount(chat(960));
  const empty = screen.getByTestId('chat.empty');
  await expect.element(empty.getByRole('heading')).toHaveTextContent('Tell Pilot what to manage');
  await expect.element(empty.css('p')).toHaveTextContent(TELL_HOW);

  const field = screen.getByTestId('chat.composer.field').element();
  const lines = () => Math.round(field.clientHeight / parseFloat(getComputedStyle(field).lineHeight));
  expect(lines()).toBe(1);
  await screen.rerender(chat(540));
  await expect.poll(lines).toBe(1);
});
