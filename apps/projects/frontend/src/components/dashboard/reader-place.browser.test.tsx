/**
 * Where the reader stands (use-reader-scroll.ts): opened at a call, its line and its bar in sight; a call
 * pressed on the rail, or stepped to by the keys, at the conversation's top, its line in sight, at a larger
 * size too; and the rail following the conversation as it is scrolled, where the keys start with no call
 * selected, a day in sight over its calls and a bar over its own.
 */

import { beforeEach, describe, expect, test } from 'vitest';
import { commands, page, userEvent } from 'vitest/browser';
import { boxOf } from 'pilot-ui/testing/boxes';
import { readerOf } from '@/testing/drawer';
import { SPICES } from '@/testing/reader';
import { pickSize } from '@/testing/size';

/** A desktop's window too low for the calls, and for the rail's lines. */
beforeEach(async () => {
  await page.viewport(1600, 180);
  await commands.desktopScreen();
});

const scrollTop = (reader: Awaited<ReturnType<typeof readerOf>>) => reader.conversation.element().scrollTop;

test('A conversation opened at a call has the call’s line and its bar marked and in sight', async () => {
  const reader = await readerOf({ selection: { call: 7, from: 'drawer' }, calls: undefined });
  // The calls come once the drawer has its width, as on the page.
  await reader.draw({ calls: SPICES.calls });

  expect(reader.bars.elements()).toHaveLength(7);
  expect(reader.selected()).toEqual({ lines: ['Call 7'], bars: ['Call 7'] });
  expect(reader.inSight(reader.line('Call 7'))).toBe(true);
  expect(reader.inSight(reader.bar('Call 7'))).toBe(true);
});

describe('The rail', () => {
  test('selects a call by a press on its line and steps through them by the up and down keys, Home and End, no further than its ends: the conversation goes to it and its line stays in sight', async () => {
    const reader = await readerOf();

    await reader.line('Call 3').click();
    expect(reader.selected()).toEqual({ lines: ['Call 3'], bars: ['Call 3'] });
    expect(Math.abs(reader.beginsAt('Call 3'))).toBeLessThan(1);
    await userEvent.keyboard('{ArrowDown}');
    expect(reader.selected().bars).toEqual(['Call 4']);
    expect(Math.abs(reader.beginsAt('Call 4'))).toBeLessThan(1);
    await userEvent.keyboard('{ArrowUp}');
    await userEvent.keyboard('{ArrowUp}');
    expect(reader.selected().lines).toEqual(['Call 2']);
    await userEvent.keyboard('{End}');
    await userEvent.keyboard('{ArrowDown}');
    expect(reader.selected()).toEqual({ lines: ['Call 7'], bars: ['Call 7'] });
    expect(reader.inSight(reader.line('Call 7'))).toBe(true);
    expect(reader.inSight(reader.bar('Call 7'))).toBe(true);
    await userEvent.keyboard('{Home}');
    await userEvent.keyboard('{ArrowUp}');
    expect(reader.selected().bars).toEqual(['Call 1']);
    expect(scrollTop(reader)).toBe(0);
    expect(reader.inSight(reader.line('Call 1'))).toBe(true);

    expect(reader.moves.select.mock.calls).toEqual([3, 4, 3, 2, 7, 1].map((call) => [call, 'rail']));
  });

  test('starts its steps at the call read where none is selected, and follows the conversation as it is scrolled; a day stays in sight over its calls, and a bar over its own', async () => {
    const reader = await readerOf();
    expect([reader.inSight(reader.line('Call 1')), reader.inSight(reader.line('Call 4'))]).toEqual([true, false]);
    const [fourth, day] = [reader.beginsAt('Call 4'), boxOf(reader.days.first()).top];

    await userEvent.wheel(reader.conversation, { delta: { y: fourth + 10 } });
    await expect.poll(() => scrollTop(reader)).toBeCloseTo(fourth + 10, 0);

    // The call read has gone 10 px past the top, its bar with it to the end of its section.
    await expect.poll(() => reader.inSight(reader.line('Call 4'))).toBe(true);
    expect(boxOf(reader.days.first()).top).toBeCloseTo(day, 0);
    expect(getComputedStyle(reader.bar('Call 4').element()).position).toBe('sticky');
    (reader.rail.element() as HTMLElement).focus();
    await userEvent.keyboard('{ArrowDown}');
    expect(reader.selected().lines).toEqual(['Call 4']);
  });

  test('goes to a call at 110 % too', async () => {
    pickSize(4);
    const reader = await readerOf();

    await reader.line('Call 4').click();

    expect(Math.abs(reader.beginsAt('Call 4'))).toBeLessThanOrEqual(1);
  });
});
