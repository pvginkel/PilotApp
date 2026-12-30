/** A phone's transcript kept at its end (use-sticky-bottom.ts) in a page that is hidden and shown again: a finger's pan lets go of the end, and one back to it picks it up again. The rest is use-sticky-bottom.browser.test.tsx's. */

import { expect, test } from 'vitest';
import { page } from 'vitest/browser';
import { hidePage, showPage } from 'pilot-ui/testing/hiding';
import { pan } from 'pilot-ui/testing/touch';
import { ReplyBody } from '@/components/chat/reply';
import { said, Transcript, turnOf } from '@/testing/chat';
import { mount } from '@/testing/mount';

const long = (name: string) => said(Array.from({ length: 60 }, (_, index) => `${name} ${index + 1}.`).join('\n\n'));
const reply = (...names: string[]) => (
  <Transcript width="100%">
    <ReplyBody turn={turnOf(names.map(long))} phantom={null} liveFrom={null} />
  </Transcript>
);

test('stands where a finger panned it to as the page is shown, what came meanwhile under it, and is at its end once a finger took it back', async () => {
  await page.viewport(390, 844);
  const screen = await mount(reply('Tent'));
  const view = screen.getByTestId('chat.body').element();
  const fromBottom = () => view.scrollHeight - view.scrollTop - view.clientHeight;
  const stuck = (now: boolean) => expect.element(screen.getByTestId('transcript')).toHaveAttribute('data-stuck', String(now));
  await expect.poll(fromBottom).toBeLessThanOrEqual(1);

  await pan({ x: 200, y: 200 }, { x: 0, y: 300 });
  await stuck(false);
  const { scrollTop } = view;
  await hidePage();
  await screen.rerender(reply('Tent', 'Stove'));
  await showPage();
  expect(view.scrollTop).toBe(scrollTop);
  expect(fromBottom()).toBeGreaterThan(1_000);

  await screen.rerender(reply('Tent'));
  await pan({ x: 200, y: 650 }, { x: 0, y: -600 });
  await expect.poll(fromBottom).toBeLessThanOrEqual(1);
  await stuck(true);
  await hidePage();
  await screen.rerender(reply('Tent', 'Stove'));
  await showPage();
  expect(fromBottom()).toBeLessThanOrEqual(1);
  await stuck(true);
});
