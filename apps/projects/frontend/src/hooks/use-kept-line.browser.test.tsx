/** The line "Load previous" keeps where it stands (use-kept-line.ts), over a transcript wired as a project's chat is (project-chat.tsx), until the reader's own input lets go of it. */

import { useRef, useState } from 'react';
import { expect, test } from 'vitest';
import { userEvent } from 'vitest/browser';
import { ChatColumn } from '@/components/chat/chat-column';
import { ReplyBody } from '@/components/chat/reply';
import { useKeptLine } from '@/hooks/use-kept-line';
import { useStickyBottom } from '@/hooks/use-sticky-bottom';
import { boxOf } from 'pilot-ui/testing/boxes';
import { Box, said, turnOf } from '@/testing/chat';
import { mount } from '@/testing/mount';

/** A chat longer than the view, its last line `<name> 30.` */
function Chat({ name }: { name: string }) {
  const words = Array.from({ length: 30 }, (_, index) => `${name} ${index + 1}.`).join('\n\n');
  return <ReplyBody turn={turnOf([said(words)])} phantom={null} liveFrom={null} />;
}

/** The latest chat, the one before it above once "Load previous" asked for it and it is `read`, and what arrived after. */
function Chats({ read = false, arrived = false }: { read?: boolean; arrived?: boolean }) {
  const container = useRef<HTMLDivElement>(null);
  const wrapper = useRef<HTMLDivElement>(null);
  const { unstick, stuck } = useStickyBottom(container, wrapper, 'chat');
  const { keepTop } = useKeptLine(container, wrapper, stuck);
  const [asked, setAsked] = useState(false);
  const loadMore = () => {
    keepTop();
    unstick();
    setAsked(true);
  };
  return (
    <div className="h-window flex flex-col" style={{ width: 420 }}>
      <ChatColumn home="panel" covered={false} container={container} wrapper={wrapper} composer={<Box />} testId="panel.chat">
        {!asked && (
          <button type="button" onClick={loadMore}>
            Load previous
          </button>
        )}
        {asked && read && <Chat name="Stage" />}
        <Chat name="Pitch" />
        {arrived && <Chat name="Boat" />}
      </ChatColumn>
    </div>
  );
}

/** Two frames, past which what a scroll or a size changed is drawn, the bar's thumb with it. */
const frames = () => new Promise((drawn) => requestAnimationFrame(() => requestAnimationFrame(drawn)));

test('lets go of the place “Load previous” keeps on a drag of its drawn bar: what arrives after grows under the view', async () => {
  const screen = await mount(<Chats />);
  const body = screen.getByTestId('chat.body');
  const scrollTop = () => body.element().scrollTop;
  await expect.poll(scrollTop).toBeGreaterThan(100);
  await userEvent.wheel(body, { delta: { y: -100_000 } });
  await expect.poll(scrollTop).toBe(0);
  const latest = screen.getByText('Pitch 1.');
  const at = boxOf(latest).top;
  await screen.getByRole('button', { name: 'Load previous' }).click();

  // The chat before lands after the press, above the line at the top of the view, which stays there.
  await screen.rerender(<Chats read />);
  await expect.element(screen.getByText('Stage 30.')).toBeInTheDocument();
  await expect.poll(scrollTop).toBeGreaterThan(100);
  expect(Math.abs(boxOf(latest).top - at)).toBeLessThanOrEqual(1);

  await frames();
  const kept = scrollTop();
  const thumb = boxOf(screen.getByTestId('chat.scrollbar.thumb'));
  const [x, y] = [thumb.left + thumb.width / 2, thumb.top + thumb.height / 2];
  await userEvent.pointer([{ coords: { x, y }, keys: '[MouseLeft>]' }, { coords: { x, y: y + 40 } }, { keys: '[/MouseLeft]' }]);
  await expect.poll(scrollTop).toBeGreaterThan(kept + 100);
  const dragged = scrollTop();
  await screen.rerender(<Chats read arrived />);
  await expect.element(screen.getByText('Boat 30.')).toBeInTheDocument();
  await frames();
  expect(scrollTop()).toBe(dragged);
});
