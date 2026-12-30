/**
 * The timeline under the UI's size, at 110 % off a phone and at 107 % on one: a jump puts an item's top
 * where it puts it at 100 %, and at 110 % the drawn bar's thumb moves the timeline as far as the pointer
 * moves it, the wheel over the bar scrolling it as over the timeline. The bar at 100 % is
 * src/components/shared/scroll-bar.browser.test.tsx's, a jump there timeline-landing.browser.test.tsx's.
 */

import { expect, test } from 'vitest';
import { page, userEvent } from 'vitest/browser';
import { boxOf } from 'pilot-ui/testing/boxes';
import { feedOf, ITEM_MARGIN } from '@/testing/feed';
import { ADA } from '@/testing/on-timeline';
import { pickSize } from '@/testing/size';
import { block, item, option, prose, timeline } from '@/testing/timeline';

/** The last step's zoom, 110 %. */
const ZOOM = 33 / 30;
/** A phone's zoom until a size is picked, 107 % (src/lib/zoom.ts). */
const PHONE_ZOOM = 32 / 30;

const TENT = block({ options: [option('Dome', { text: 'up in five minutes' }), option('Tunnel')] });

/** The feed opened at a decision under its opening, enough notices after it that a jump to it scrolls the timeline. */
async function openedAtDecision() {
  const items = [
    item({ id: 'opening', kind: 'opening', title: 'The trip', body: null, author: ADA, words: 'Plan the camping trip.' }),
    item({ id: 'tent', title: 'Which tent?', body: [prose('Which tent for the trip?'), { type: 'block', block: TENT }] }),
    ...Array.from({ length: 8 }, (_, index) =>
      item({ id: `n${index + 1}`, kind: 'notice', title: `Notice ${index + 1}`, body: [prose('A notice that takes\n\na few lines\n\nof the timeline.')] }),
    ),
  ];
  const feed = await feedOf({ data: timeline(items), address: { item: 'tent', block: null, press: undefined } });
  return { ...feed, top: () => boxOf(feed.item('tent')).top - boxOf(feed.root).top };
}

test('at 110 % a jump puts an item’s top where it does at 100 %; the drawn bar’s thumb moves the timeline as far as the pointer moves it, and the wheel over the bar scrolls it as over the timeline', async () => {
  await page.viewport(1600, 800);
  pickSize(4);
  const { screen, root, top, scrollTop } = await openedAtDecision();
  await expect.poll(() => Math.round(top())).toBe(Math.round(ITEM_MARGIN * ZOOM));

  const [bar, thumb] = ['timeline.scrollbar', 'timeline.scrollbar.thumb'].map((testId) => screen.getByTestId(testId));
  await root.hover();
  await expect.element(thumb).toBeVisible();
  const { scrollHeight, clientHeight } = root.element();
  const [track, grip] = [boxOf(bar), boxOf(thumb)];
  /** How far the timeline scrolls for a pixel of the window's the thumb moves. */
  const ratio = (scrollHeight - clientHeight) / (track.height - grip.height);
  const from = scrollTop();
  const [x, y] = [grip.x + grip.width / 2, grip.y + grip.height / 2];
  await userEvent.pointer([
    { coords: { x, y }, keys: '[MouseLeft>]' },
    ...[12, 24, 36, 48, 60].map((by) => ({ coords: { x, y: y + by } })),
  ]);
  await userEvent.pointer('[/MouseLeft]');
  await expect.poll(scrollTop).toBeCloseTo(from + 60 * ratio, -0.5);

  const before = scrollTop();
  await bar.wheel({ delta: { y: -120 } });
  await expect.poll(scrollTop).toBeCloseTo(before - 120 / ZOOM, 0);
});

test('on a phone, at 107 %, a jump puts an item’s top where it does at 100 %', async () => {
  await page.viewport(390, 844);
  const { top } = await openedAtDecision();
  // The scroll stands at a whole pixel of the window's, 85⅓ of them at 107 %.
  await expect.poll(() => Math.abs(top() - ITEM_MARGIN * PHONE_ZOOM)).toBeLessThanOrEqual(1);
});
