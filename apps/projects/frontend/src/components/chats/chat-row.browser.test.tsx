/**
 * A row of Chat's list (chat-list.tsx, chat-mark.tsx, chat-where.tsx; F178.2) on its list: its status
 * mark, running and pulsing while its party answers, or stopped; its title, cut on one line; the dot of
 * a reply not seen; the people in it, on a phone two at most; and under the title where it runs and the
 * time of its last message, today's and an earlier day's; and the open chat's, selected. That a row
 * follows its chat live is tests/chats/list.spec.ts's, and what a time reads as its days pass
 * src/lib/utils/time-format.test.ts's.
 */

import { expect, test } from 'vitest';
import { page } from 'vitest/browser';
import type { ListedChat } from '@/hooks/use-chat-list';
import { boxOf, textsOf } from 'pilot-ui/testing/boxes';
import { STARTED } from '@/testing/chat-lines';
import { chatOf, IN_CAMP, WholeChatList } from '@/testing/chats';
import { stopClock } from 'pilot-ui/testing/clock';
import { cssColour } from 'pilot-ui/testing/colours';
import { environment } from '@/testing/fleet';
import { mount } from '@/testing/mount';

const WORDS = 'Where is the tent that we packed for the long trip up the mountain last summer?';
const RILEY = { handle: 'riley', name: 'Riley Invented', initials: 'RI', avatar_slot: 2 };
const BEA = { handle: 'bea', name: 'Bea Invented', initials: 'BI', avatar_slot: 3 };
const CARA = { handle: 'cara', name: 'Cara Invented', initials: 'CI', avatar_slot: 4 };

const FLEET = { read: true, environments: [environment('camp', { name: 'The camp' })] };

test('a row: the status mark, the title cut with its tooltip, the unread dot, its people, and under the title where it runs and the time', async () => {
  stopClock(STARTED);
  const list = (over: Partial<ListedChat>) => (
    <WholeChatList chats={[chatOf('camp', { ...IN_CAMP, title: WORDS, people: [RILEY], ...over }), chatOf('pilot')]} fleet={FLEET} />
  );
  const screen = await mount(list({ answering: true }));
  const partOf = (chat: string, part: string) => screen.css(`[data-chat-id="${chat}"]`).getByTestId(`chats.list.row.${part}`);
  const part = (name: string) => partOf('camp', name);

  // Running while Claude answers: the filled dot in the success colour, pulsing.
  await expect.element(part('mark')).toHaveAttribute('title', 'Running');
  await expect.element(part('mark')).toHaveAttribute('aria-label', 'Running');
  await expect.element(part('mark')).toHaveClass('answering');
  expect(getComputedStyle(part('mark').element()).animationName).toBe('live-pulse');

  // The title on one line, cut, the whole title its tooltip.
  await expect.element(part('title')).toHaveTextContent(WORDS);
  await expect.element(part('title')).toHaveAttribute('title', WORDS);
  const { scrollWidth, clientWidth } = part('title').element();
  expect(scrollWidth).toBeGreaterThan(clientWidth);
  expect(boxOf(part('title')).height).toBeLessThan(30);

  // Its people: the sender, their name the tooltip.
  const faces = part('people').css('.avatar');
  await expect.element(faces).toHaveLength(1);
  await expect.element(faces).toHaveAttribute('title', 'Riley Invented');
  await expect.element(faces).toHaveTextContent('RI');

  // Under the title: the environment by its name in the fleet and the folder, the two as text the tooltip; Pilot's mark and "Pilot".
  await expect.element(part('where.env')).toHaveTextContent('The camp');
  await expect.element(part('where.folder')).toHaveTextContent('Camp');
  await expect.element(part('where')).toHaveAttribute('title', 'The camp · Camp');
  expect(Math.abs(boxOf(part('where.env')).y - boxOf(part('title')).bottom)).toBeLessThan(8);
  await expect.element(partOf('pilot', 'where.pilot')).toHaveTextContent('Pilot');
  await expect.element(partOf('pilot', 'where')).toHaveAttribute('title', 'Pilot');
  expect(partOf('pilot', 'where.env').query()).toBeNull();

  // The time of its last message: the clock today, the full stamp its tooltip.
  await expect.element(part('time')).toHaveTextContent('11:00');
  expect(part('time').element().getAttribute('title')).toMatch(/2026/);
  expect(part('unread').query()).toBeNull();

  // The reply's end: running still, no longer pulsing, the dot for a reply not seen.
  await screen.rerender(list({ unread: true }));
  await expect.element(part('mark')).not.toHaveClass('answering');
  await expect.element(part('mark')).toHaveAttribute('title', 'Running');
  await expect.element(part('unread')).toBeVisible();
  await expect.element(part('unread')).toHaveAttribute('aria-label', 'Unread reply');

  // Stopped: the square's outline, muted.
  await screen.rerender(list({ running: false }));
  await expect.element(part('mark')).toHaveAttribute('title', 'Stopped');
  await expect.element(part('mark')).toHaveClass('stopped');
});

test('the time of a last message on an earlier day is the weekday within the week, and the day and the month beyond, the full stamp its tooltip', async () => {
  stopClock(STARTED);
  // One day before today, six and seven.
  const sent = { one: '2026-10-19T09:00:00Z', six: '2026-10-14T09:00:00Z', seven: '2026-10-13T09:00:00Z' };
  const screen = await mount(<WholeChatList chats={Object.entries(sent).map(([id, at]) => chatOf(id, { last_message_at: at }))} />);
  const time = (chat: string) => screen.css(`[data-chat-id="${chat}"]`).getByTestId('chats.list.row.time');
  await expect.element(time('one')).toHaveTextContent('Mon');
  await expect.element(time('one')).toHaveAttribute('title', 'Monday, 19 October 2026 at 11:00:00 CEST');
  await expect.element(time('six')).toHaveTextContent('Wed');
  await expect.element(time('six')).toHaveAttribute('title', 'Wednesday, 14 October 2026 at 11:00:00 CEST');
  await expect.element(time('seven')).toHaveTextContent('13 Oct');
  await expect.element(time('seven')).toHaveAttribute('title', 'Tuesday, 13 October 2026 at 11:00:00 CEST');
});

test('the open chat’s row is on the primary’s tint, the primary’s line at its left, its status mark centred 21.5 px in', async () => {
  const screen = await mount(<WholeChatList chats={[chatOf('open'), chatOf('other')]} open="open" />);
  const [row, other] = ['open', 'other'].map((chat) => screen.css(`[data-chat-id="${chat}"]`));
  await expect.element(row).toHaveAttribute('aria-current', 'page');
  await expect.element(other).not.toHaveAttribute('aria-current');
  const { backgroundColor, borderLeftColor } = getComputedStyle(row.element());
  expect(backgroundColor).toBe(cssColour('hsl(var(--primary-muted))'));
  expect(borderLeftColor).toBe(cssColour('hsl(var(--primary))'));
  const mark = boxOf(row.getByTestId('chats.list.row.mark'));
  expect(mark.x + mark.width / 2 - boxOf(row).x).toBe(21.5);
});

test('on a phone shows at most two avatars, where more than two are in the chat the first person’s and "+N" for the rest', async () => {
  await page.viewport(390, 844);
  const list = (people: ListedChat['people']) => <WholeChatList chats={[chatOf('c1', { people })]} />;
  const screen = await mount(list([BEA, CARA]));
  const faces = screen.getByTestId('chats.list.row.people').css('.avatar');
  expect(textsOf(faces)).toEqual(['BI', 'CI']);

  // Three: the first person's and "+2", the rest's names its tooltip.
  await screen.rerender(list([BEA, CARA, RILEY]));
  await expect.poll(() => textsOf(faces)).toEqual(['BI', '+2']);
  await expect.element(screen.getByTestId('chats.list.row.people.more')).toHaveAttribute('title', 'Cara Invented, Riley Invented');
});
