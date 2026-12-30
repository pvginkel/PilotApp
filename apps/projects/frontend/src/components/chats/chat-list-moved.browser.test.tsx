/**
 * The open chat's row where a message moves it in Chat's list (chat-list.tsx; F178.1): the list scrolls
 * as little as keeps it in view, down past its fold as other chats move over it, or back to its top; in
 * a page that is hidden it does so as the page is shown.
 * That the rows move live, the newest first, is tests/chats/list.spec.ts's.
 */

import { describe, expect, test } from 'vitest';
import { page } from 'vitest/browser';
import type { ListedChat } from '@/hooks/use-chat-list';
import { boxOf } from 'pilot-ui/testing/boxes';
import { hidePage, showPage } from 'pilot-ui/testing/hiding';
import { chatOf, WholeChatList } from '@/testing/chats';
import { mount } from '@/testing/mount';

const OPEN = chatOf('open', { title: 'Which tent?' });
const NEWER = Array.from({ length: 8 }, (_, n) => chatOf(`newer-${n + 1}`, { title: `Chat ${n + 1}` }));

test('keeps the open chat’s row in view where a message moves it, down past the list’s fold or back to its top', async () => {
  await page.viewport(1280, 480);
  const drawn = (chats: ListedChat[]) => <WholeChatList chats={chats} open="open" />;
  const older = Array.from({ length: 3 }, (_, n) => chatOf(`older-${n + 1}`));
  const screen = await mount(drawn([OPEN, ...older]));
  const find = screen.getByTestId('chats.list.find');
  const row = (id: string) => screen.css(`[data-chat-id="${id}"]`);
  await expect.element(find).toBeInViewport();
  await expect.element(row('open')).toBeInViewport({ ratio: 1 });

  // Chats newer than it move it down past the list's fold: the rows scroll to keep it in view.
  const newest = [...NEWER].reverse();
  await screen.rerender(drawn([...newest, OPEN, ...older]));
  await expect.element(row('open')).toBeInViewport({ ratio: 1 });
  await expect.element(find).not.toBeInViewport();
  await expect.element(row(newest[0].id)).not.toBeInViewport();

  // A message puts it first again: in view at the list's top.
  await screen.rerender(drawn([OPEN, ...newest, ...older]));
  await expect.element(row('open')).toBeInViewport({ ratio: 1 });
});

describe('In a page hidden and shown again', () => {
  const newest = [...NEWER].reverse();
  const older = Array.from({ length: 6 }, (_, n) => chatOf(`older-${n + 1}`));
  const [first, moved] = [
    [OPEN, ...newest, ...older],
    [...newest, OPEN, ...older],
  ];

  /** The list in a low window, its open chat's row first. */
  async function listed() {
    await page.viewport(1280, 480);
    const screen = await mount(<WholeChatList chats={first} open="open" />);
    const pane = screen.css('.cl-scroll');
    const row = screen.css('[data-chat-id="open"]');
    return {
      screen,
      row,
      top: () => pane.element().scrollTop,
      /** The reader scrolls it, on to its `scroll` event. */
      scrollTo: async (top: number) => {
        const heard = new Promise((done) => pane.element().addEventListener('scroll', done, { once: true }));
        pane.element().scrollTo({ top });
        await heard;
      },
      /** How far the row's foot stands under the pane's. */
      past: () => boxOf(row).bottom - boxOf(pane).bottom,
      redraw: (chats: ListedChat[], over: Partial<Parameters<typeof WholeChatList>[0]> = {}) => screen.rerender(<WholeChatList chats={chats} open="open" {...over} />),
    };
  }

  test('the row moved meanwhile is in view as the page is shown, scrolled to as little as on a page in sight, and once', async () => {
    const inSight = await listed();
    await inSight.redraw(moved);
    const stood = inSight.top();
    expect(stood).toBeGreaterThan(0);
    expect(inSight.past()).toBeCloseTo(0, 0);
    await inSight.screen.unmount();

    const { redraw, top, past, scrollTo } = await listed();
    await hidePage();
    // Moved twice: from where it stands at the last.
    await redraw([...newest, ...older.slice(1), OPEN, older[0]]);
    await redraw(moved);
    await showPage();
    expect(top()).toBe(stood);
    expect(past()).toBeCloseTo(0, 0);

    await scrollTo(0);
    await redraw([...moved]);
    await hidePage();
    await showPage();
    expect(top()).toBe(0);
  });

  test('a row that another chat’s, opened after its move, took the place of is not scrolled to', async () => {
    const { redraw, top } = await listed();
    await hidePage();
    await redraw(moved);
    await redraw(moved, { open: newest[0].id });
    await showPage();
    expect(top()).toBe(0);
  });

  test('rows that a failed read took away after the move leave nothing to scroll to', async () => {
    const { screen, redraw, top } = await listed();
    await hidePage();
    await redraw(moved);
    await redraw(moved, { failed: true });
    await showPage();
    await expect.element(screen.getByTestId('chats.list.failed')).toBeVisible();
    expect(top()).toBe(0);
  });
});
