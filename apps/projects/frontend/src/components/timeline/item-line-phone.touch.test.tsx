/**
 * A done line under a finger on a phone (F13.9): Undo stands alone among its actions, its attachment,
 * its time and its answer staying; a tap on it opens what its title opens, on its attachment the
 * attachment, and on Undo undoes and opens nothing. On a wait's, with nothing behind it, a tap opens
 * the menu of its actions under it, *Copy link*, which stays for its check, and Discuss, never Undo,
 * and a tap on it again or anywhere else closes it, doing nothing else (F187.2). A work item's line,
 * and one with Pilot's job on it, are item.browser.test.tsx's; that a line's document opens as a view
 * over the Timeline, and Back from it, tests/timeline/phone-items.spec.ts's.
 */

import { beforeEach, expect, test, vi } from 'vitest';
import { page, type Locator } from 'vitest/browser';
import { PhoneTabs } from '@/components/projects/phone-project';
import { boxOf, textsOf } from 'pilot-ui/testing/boxes';
import { copies } from 'pilot-ui/testing/clipboard';
import { stopClock } from 'pilot-ui/testing/clock';
import { boxOfItem } from '@/testing/item-box';
import { drawn } from '@/testing/item-line';
import { mount, newToasts } from '@/testing/mount';
import { ADA, AT_PROJECT, OnTimeline } from '@/testing/on-timeline';
import { attachment, block, done, item } from '@/testing/timeline';
import { tap } from 'pilot-ui/testing/touch';
import { writes } from '@/testing/writes';

beforeEach(() => page.viewport(390, 844));

/** A tap on the middle of an element. */
function press(locator: Locator) {
  const { left, top, width, height } = boxOf(locator);
  return tap({ x: left + width / 2, y: top + height / 2 });
}

test('shows Undo alone among its actions, its attachment, time and answer staying; a tap on it opens its document, on its attachment the attachment, and on Undo undoes, opening nothing', async () => {
  const notes = attachment('Shelter notes');
  const shelter = item({
    title: 'Which shelter?',
    body: [{ type: 'block', block: block({ answer: 'Tunnel', by: ADA, at: '2026-10-20T09:20:00Z' }) }],
    attachments: [notes],
    done: done({ by: ADA, undo: true }),
  });
  const onUndo = vi.fn(() => Promise.resolve());
  const { screen, root } = await boxOfItem(shelter, { writes: writes({ undo: onUndo }) });
  const part = (name: string) => root.getByTestId(`timeline.line.${name}`);
  const address = screen.getByTestId('address');
  const items = `${AT_PROJECT}/items/${shelter.id}`;

  await expect.element(root).toHaveAttribute('data-state', 'done');
  await expect.element(part('title')).toHaveTextContent('Which shelter?');
  await expect.element(part('said')).toHaveTextContent('Tunnel');
  for (const shown of ['kind', 'time', 'attachment', 'undo']) await expect.element(part(shown)).toBeVisible();
  for (const none of ['open', 'link', 'discuss']) expect(part(none).query()).toBeNull();

  await press(part('undo'));
  expect(onUndo.mock.calls).toEqual([[shelter.id]]);
  await expect.element(address).toHaveTextContent('/');

  await press(part('said'));
  await expect.element(address).toHaveTextContent(`${AT_PROJECT}/documents/${shelter.id}`);
  await press(part('attachment'));
  await expect.element(address).toHaveTextContent(`${items}/attachments/${notes.id}`);
});

test('of a wait opens the menu of its actions under it, Copy link, which stays for its check, and Discuss, no Undo; a tap on it again or elsewhere closes it and does nothing else', async () => {
  const wait = item({
    kind: 'card_wait',
    form: 'wait',
    title: 'The card is done',
    wait: { cards: ['PL-3'], states: ['Done'], due_at: null, firings: [], note: 'The card read Done at 09:40', request: { label: 'Check now', open: false, refusal: 'it is done' } },
    done: done({ cause: 'marked' }),
  });
  const [discuss, onTab, toasts] = [vi.fn(), vi.fn(), newToasts()];
  const screen = await mount(
    <div className="flex h-window flex-col">
      <div className="project-main">
        <div className="phone-page">
          <OnTimeline discuss={discuss}>{drawn(wait)}</OnTimeline>
        </div>
        <PhoneTabs draft={false} tab="timeline" count={0} unread={false} onTab={onTab} keyboardUp={false} />
      </div>
    </div>,
    { toasts },
  );
  const part = (name: string) => screen.getByTestId(`timeline.line.${name}`);
  const [title, menu, copy] = [part('title'), part('menu'), part('menu.link')];
  const gone = () => expect.element(menu).not.toBeInTheDocument();

  await expect.element(screen.getByTestId('timeline.item')).toHaveAttribute('data-state', 'done');
  for (const none of [part('undo'), part('link'), part('discuss'), menu]) expect(none.query()).toBeNull();
  await press(title);
  await expect.element(menu.getByRole('menuitem')).toHaveLength(2);
  expect(textsOf(menu.getByRole('menuitem'))).toEqual(['Copy link', 'Discuss']);
  await expect.element(copy.css('.lucide-link')).toBeVisible();
  await expect.element(screen.getByTestId('address')).toHaveTextContent('/');
  await press(title);
  await gone();

  await press(title);
  await expect.element(menu).toBeVisible();
  const feed = boxOf(screen.getByTestId('timeline'));
  await tap({ x: feed.left + 4, y: feed.top + 4 });
  await gone();

  // The tap that closes it does nothing else: the tab under it takes the next one.
  const plan = screen.getByRole('tab', { name: 'Plan' });
  await press(title);
  await expect.element(menu).toBeVisible();
  await press(plan);
  await gone();
  expect(onTab).not.toHaveBeenCalled();
  await press(plan);
  expect(onTab.mock.calls).toEqual([['plan']]);

  // The check stands until the clock moves, as long as the test looks at it.
  stopClock();
  const copied = copies();
  await press(part('wait-note'));
  await press(copy);
  await expect.element(copy).toHaveAttribute('data-copy-state', 'success');
  expect(toasts.showSuccess.mock.calls).toEqual([['Link copied', 'copy']]);
  expect(await copied.text()).toBe(wait.link);
  await expect.element(menu).toBeVisible();
  await press(part('menu.discuss'));
  expect(discuss.mock.calls).toEqual([[wait.link]]);
  await gone();
});
