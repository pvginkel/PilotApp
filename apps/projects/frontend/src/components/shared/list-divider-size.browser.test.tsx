/**
 * The lists' divider under the UI's size, between Chat's list and the conversation: at 110 % it stands
 * under the pointer that drags it, a pixel of the window's less than one of the page's, and the lists'
 * widest is half the window, which a pick of the step, firing no `resize`, moves too. Its bounds and
 * its keys at 100 % are list-divider.browser.test.tsx's.
 */

import { useState } from 'react';
import { expect, test } from 'vitest';
import { page, userEvent } from 'vitest/browser';
import '@/components/chats/chats.css';
import { ListDivider } from '@/components/shared/list-divider';
import { SizeSlider } from '@/components/shell/profile-menu';
import { usePageListWidth } from '@/hooks/use-list-width';
import { boxOf } from 'pilot-ui/testing/boxes';
import { mount } from '@/testing/mount';
import { pickSize } from '@/testing/size';

const WIDE = 1600;
/** The first step's zoom and the last's, 97 % and 110 %. */
const [LEAST, MOST] = [29 / 30, 33 / 30];

/** Chat's screen off a phone (chat-screen.tsx), the slider of the UI's size in the conversation. */
function Chats() {
  const [columns, setColumns] = useState<HTMLDivElement | null>(null);
  usePageListWidth();
  return (
    <div className="flex h-window flex-col">
      <section className="chats grow">
        <div ref={setColumns} className="cs">
          <div className="cl-page">
            <aside className="cl" data-testid="list" />
            <ListDivider columns={columns} testId="divider" />
          </div>
          <main className="cv">
            <SizeSlider />
          </main>
        </div>
      </section>
    </div>
  );
}

test('at 110 % the lists’ divider follows the pointer; the lists’ widest is half the window, and follows a pick of the step', async () => {
  await page.viewport(WIDE, 800);
  pickSize(4);
  const screen = await mount(<Chats />);
  const divider = screen.getByTestId('divider');
  const width = () => boxOf(screen.getByTestId('list')).width;
  /** Where the line's middle stands across the window. */
  const middle = () => boxOf(divider).x + boxOf(divider).width / 2;
  const reads = async (now: number, most: number) => {
    await expect.element(divider).toHaveAttribute('aria-valuenow', String(now));
    await expect.element(divider).toHaveAttribute('aria-valuemax', String(most));
  };
  /** Drags the line `by` pixels of the window's, the line staying under the pointer unless the list is at its widest first. */
  const drag = async (by: number, held = false) => {
    const from = middle();
    await userEvent.pointer([
      { coords: { x: from, y: 400 }, keys: '[MouseLeft>]' },
      ...[1, 2, 3, 4].map((move) => ({ coords: { x: from + (by * move) / 4, y: 400 } })),
    ]);
    if (!held) await expect.poll(() => Math.abs(middle() - (from + by))).toBeLessThanOrEqual(1);
    await userEvent.pointer('[/MouseLeft]');
  };

  await reads(300, Math.floor(WIDE / MOST / 2));
  await drag(60);
  // 60 px of the window are 55 of the page's at 110 %.
  await reads(355, Math.floor(WIDE / MOST / 2));
  expect(width()).toBeCloseTo(355 * MOST, 0);

  const size = screen.getByRole('slider', { name: 'Size' });
  (size.element() as HTMLElement).focus();
  await userEvent.keyboard('{ArrowLeft}{ArrowLeft}{ArrowLeft}{ArrowLeft}');
  await expect.element(size).toHaveAttribute('aria-valuetext', '97%');
  const widest = Math.floor(WIDE / LEAST / 2);
  await reads(355, widest);
  await drag(1000, true);
  await reads(widest, widest);
  expect(Math.abs(width() - WIDE / 2)).toBeLessThanOrEqual(1);
});
