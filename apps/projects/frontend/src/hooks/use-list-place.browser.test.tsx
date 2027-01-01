/**
 * A list on a phone keeps its place (use-list-place.ts) as its box gets taller while a view covers it and shorter
 * again after that, which the browser alone doesn't give it back near its end. That the home's list and Chat's have
 * it, under the shell's own bars, is tests/chats/phone.spec.ts's.
 */

import { useRef } from 'react';
import { expect, test } from 'vitest';
import { useListPlace } from '@/hooks/use-list-place';
import { mount } from '@/testing/mount';

const ROWS = 40;
const SHORT = 400;
const TALL = 520;
/** As far as the list scrolls in its short box and in its tall one. */
const [END, TALL_END] = [ROWS * 20 - SHORT, ROWS * 20 - TALL];

function List({ height, kept }: { height: number; kept?: boolean }) {
  const list = useRef<HTMLDivElement>(null);
  useListPlace(list, kept);
  return (
    <div ref={list} data-testid="list" style={{ height, overflowY: 'auto' }}>
      <div style={{ height: ROWS * 20 }}>Forty rows</div>
    </div>
  );
}

/** Two frames, past which a scroll's event has come and an observer has heard of a size. */
const settled = () => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)));

async function drawn(kept?: boolean) {
  const list = (height: number) => <List height={height} kept={kept} />;
  const screen = await mount(list(SHORT));
  const box = screen.getByTestId('list').element();
  return {
    at: () => box.scrollTop,
    scroll: async (to: number) => {
      box.scrollTop = to;
      await settled();
    },
    size: async (height: number) => {
      await screen.rerender(list(height));
      await settled();
    },
  };
}

test.each([
  ['its end', END],
  ['near its end, past what the taller box scrolls', END - 30],
  ['half-way', 150],
])('a list at %s is there again once its box is as it was', async (_, place) => {
  const { at, scroll, size } = await drawn();
  await scroll(place);
  await size(TALL);
  expect(at()).toBe(Math.min(place, TALL_END));
  await size(SHORT);
  expect(at()).toBe(place);
});

test('a list that is scrolled in the taller box stays where it was scrolled to', async () => {
  const { at, scroll, size } = await drawn();
  await scroll(END);
  await size(TALL);
  await scroll(100);
  await size(SHORT);
  expect(at()).toBe(100);
});

test('a list off a phone is let be', async () => {
  const { at, scroll, size } = await drawn(false);
  await scroll(END);
  await size(TALL);
  await size(SHORT);
  expect(at()).toBe(TALL_END);
});
