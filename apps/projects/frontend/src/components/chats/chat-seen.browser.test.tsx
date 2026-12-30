/**
 * A reply below where the reader of a chat of Chat's scrolled (use-chat-end.ts, use-seen.ts; F178.5):
 * its dot stands on the chat's row until they scroll to the chat's end, where the chat is marked as
 * seen, and a mark that fails is made again the next time the chat shows at its end. That the mark
 * is kept on the server and takes the dot off on the person's other device, and that a reply watched
 * as it lands leaves none, is tests/chats/composer.spec.ts's.
 */

import { expect, test, vi } from 'vitest';
import { userEvent } from 'vitest/browser';
import type { ChatTranscript } from '@/hooks/use-chat-transcript';
import { ended, lineIn, recordsOf, said, sent } from '@/testing/chat-lines';
import { chatOf, IN_CAMP, OpenedChat, transcriptOf, WholeChatList } from '@/testing/chats';
import { held } from 'pilot-ui/testing/held';
import { mount } from '@/testing/mount';
import { own } from '@/testing/own';

const ROUTE = said(Array.from({ length: 40 }, (_, index) => `Stage ${index + 1}, by the lake.`).join('\n\n'));

test('leaves its dot until they scroll to the chat’s end; a mark that fails is made again the next time the chat shows at its end', async () => {
  const id = own('c1');
  const mark = vi.fn<() => Promise<void>>();
  const drawn = (unread: boolean, transcript: ChatTranscript) => {
    const chat = chatOf(id, { ...IN_CAMP, unread });
    return (
      <WholeChatList chats={[chat]} open={id}>
        <OpenedChat chat={chat} transcript={transcript} mark={mark} />
      </WholeChatList>
    );
  };
  const read = [sent('Plan the route.', 1, 'ada'), ROUTE, ended()];
  const screen = await mount(drawn(false, transcriptOf({ records: recordsOf(...read) })));
  const [body, dot] = [screen.getByTestId('chat.body'), screen.getByTestId('chats.list.row.unread')];
  const fromEnd = () => {
    const { scrollHeight, scrollTop, clientHeight } = body.element();
    return scrollHeight - scrollTop - clientHeight;
  };
  const wheel = (y: number) => userEvent.wheel(body, { delta: { y } });
  await expect.poll(fromEnd).toBeLessThanOrEqual(1);

  // Scrolled up, a reply that ends below the view puts the dot on its row.
  await wheel(-600);
  await expect.poll(fromEnd).toBeGreaterThan(400);
  const further = transcriptOf({ records: recordsOf(...read, sent('And the tent?', 2, 'ada'), lineIn(2, said('The dome.')), ended({}, 2)) });
  await screen.rerender(drawn(true, further));
  await expect.element(dot).toBeVisible();
  expect(mark).not.toHaveBeenCalled();

  // Scrolled to the end, it is shown there, its dot gone; its mark fails.
  const refused = held();
  mark.mockReturnValueOnce(refused.promise);
  await wheel(100_000);
  await expect.poll(() => mark).toHaveBeenCalledOnce();
  await expect.element(dot).not.toBeInTheDocument();
  refused.reject(new Error('Editors only'));

  // Away from its end the dot is back, the mark not made; at its end again the mark is made again.
  await wheel(-600);
  await expect.element(dot).toBeVisible();
  expect(mark).toHaveBeenCalledOnce();
  const marked = held();
  mark.mockReturnValueOnce(marked.promise);
  await wheel(100_000);
  await expect.poll(() => mark).toHaveBeenCalledTimes(2);
  await expect.element(dot).not.toBeInTheDocument();
  marked.resolve();
  await screen.rerender(drawn(false, further));
  await expect.element(dot).not.toBeInTheDocument();
  expect(mark).toHaveBeenCalledTimes(2);
});
