/** A phone's timeline in a page that is hidden and shown again: at what a finger panned it to, also where something above that grew meanwhile, and at its end once that is back in reach. A page with a mouse is timeline-hidden.browser.test.tsx's. */

import { expect, test } from 'vitest';
import { page } from 'vitest/browser';
import { hidePage, showPage } from 'pilot-ui/testing/hiding';
import { pan } from 'pilot-ui/testing/touch';
import { feedOf } from '@/testing/feed';
import { item, prose, timeline } from '@/testing/timeline';

const notices = (count: number, first = 'The suite is green.') =>
  timeline(
    Array.from({ length: count }, (_, index) =>
      item({ id: `n${index + 1}`, kind: 'notice', title: `Notice ${index + 1}`, body: [prose(`${index === 0 ? first : 'The suite is green.'}\n\nIt ran in nine minutes.`)] }),
    ),
  );

test('it stands where a finger panned it to, what came meanwhile under it, and at its end once a finger took it back there', async () => {
  await page.viewport(390, 844);
  const { item: box, fromEnd, scrollTop, redraw } = await feedOf({ data: notices(12) });
  await expect.poll(fromEnd).toBeLessThan(2);
  await pan({ x: 200, y: 300 }, { x: 0, y: 300 });
  await expect.poll(fromEnd).toBeGreaterThan(200);
  await hidePage();
  await redraw({ data: notices(13) });
  await showPage();
  const stood = scrollTop();
  expect(fromEnd()).toBeGreaterThan(300);

  await pan({ x: 200, y: 700 }, { x: 0, y: -650 });
  await expect.poll(fromEnd).toBeLessThan(2);
  expect(scrollTop()).toBeGreaterThan(stood);
  await hidePage();
  await redraw({ data: notices(14) });
  await showPage();
  expect(fromEnd()).toBeLessThan(2);
  await expect.element(box('n14')).toBeInViewport();
});

test('what is read stands where a finger panned it to, something above it higher by then', async () => {
  await page.viewport(390, 844);
  const { item: box, topOf, fromEnd, scrollTop, redraw } = await feedOf({ data: notices(12) });
  await expect.poll(fromEnd).toBeLessThan(2);
  await pan({ x: 200, y: 300 }, { x: 0, y: 300 });
  await expect.poll(fromEnd).toBeGreaterThan(200);
  // The last of the pan's scrolls may have its event to come.
  await new Promise((drawn) => requestAnimationFrame(() => requestAnimationFrame(drawn)));
  const [stood, scrolled] = [topOf(box('n9')), scrollTop()];
  await hidePage();
  await redraw({ data: notices(12, 'The suite is red.\n\n'.repeat(8)) });
  await showPage();
  expect(Math.abs(topOf(box('n9')) - stood)).toBeLessThanOrEqual(1);
  expect(scrollTop() - scrolled).toBeGreaterThan(100);
});
