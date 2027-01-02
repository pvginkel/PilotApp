/** A chat seen at its end (use-seen.ts; F43, F178.5), and the dot its use draws from it: whether a reply is unread, as the server says it, and the page does not show the chat at its end. */

import { InView } from 'pilot-ui';
import { expect, test, vi } from 'vitest';
import { shownAtEnd, useSeen, useShownAtEnd } from '@/hooks/use-seen';
import { held } from 'pilot-ui/testing/held';
import { mount } from '@/testing/mount';

const KEY = 'camping';

/** The tab of a chat with its dot, over the chat where it shows, at its end or not. */
function chatOf(mark: () => Promise<void>) {
  const shown = shownAtEnd();
  function Dot({ unread }: { unread: boolean }) {
    const atItsEnd = useShownAtEnd(shown, KEY);
    return unread && !atItsEnd && <span data-testid="dot">Unread reply</span>;
  }
  function Chat({ atEnd, unread }: { atEnd: boolean; unread: boolean }) {
    useSeen(KEY, atEnd, unread, { shown, form: 'chat.read', fields: { project: KEY }, mark, pending: false });
    return <p>The chat</p>;
  }
  return ({ unread, atEnd }: { unread: boolean; atEnd: boolean | null }) => (
    <>
      <Dot unread={unread} />
      {atEnd !== null && <Chat atEnd={atEnd} unread={unread} />}
    </>
  );
}

test('a reply watched arriving at the chat’s end leaves no dot: it is marked seen, and none stands while the mark is on its way or once the chat is left', async () => {
  const write = held();
  const mark = vi.fn(() => write.promise);
  const drawn = chatOf(mark);
  const screen = await mount(drawn({ unread: false, atEnd: true }));
  const dot = screen.getByTestId('dot');
  expect(mark).not.toHaveBeenCalled();

  await screen.rerender(drawn({ unread: true, atEnd: true }));
  await expect.poll(() => mark).toHaveBeenCalledOnce();
  await expect.element(dot).not.toBeInTheDocument();
  write.resolve();
  await screen.rerender(drawn({ unread: false, atEnd: true }));
  await screen.rerender(drawn({ unread: false, atEnd: null }));
  await expect.element(screen.getByText('The chat')).not.toBeInTheDocument();
  await expect.element(dot).not.toBeInTheDocument();
  expect(mark).toHaveBeenCalledOnce();
});

test('a reply that came below where the reader scrolled has its dot, unmarked, until they scroll to the chat’s end', async () => {
  const mark = vi.fn(() => Promise.resolve());
  const drawn = chatOf(mark);
  const screen = await mount(drawn({ unread: false, atEnd: false }));
  const dot = screen.getByTestId('dot');
  await expect.element(dot).not.toBeInTheDocument();

  await screen.rerender(drawn({ unread: true, atEnd: false }));
  await expect.element(dot).toBeVisible();
  expect(mark).not.toHaveBeenCalled();

  await screen.rerender(drawn({ unread: true, atEnd: true }));
  await expect.poll(() => mark).toHaveBeenCalledOnce();
  await expect.element(dot).not.toBeInTheDocument();
});

test('a reply that comes while the chat is out of view has its dot, unmarked, until the chat is in view at its end again', async () => {
  const mark = vi.fn(() => Promise.resolve());
  const drawn = chatOf(mark);
  const at = (inView: boolean, unread: boolean) => <InView value={inView}>{drawn({ unread, atEnd: true })}</InView>;
  const screen = await mount(at(true, false));
  const dot = screen.getByTestId('dot');
  await screen.rerender(at(false, false));
  await screen.rerender(at(false, true));
  await expect.element(dot).toBeVisible();
  expect(mark).not.toHaveBeenCalled();

  await screen.rerender(at(true, true));
  await expect.poll(() => mark).toHaveBeenCalledOnce();
  await expect.element(dot).not.toBeInTheDocument();
});
