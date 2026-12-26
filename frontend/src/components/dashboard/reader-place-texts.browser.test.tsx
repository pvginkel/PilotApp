/**
 * The place read in the reader as a conversation's texts come (use-reader-scroll.ts; F165.2, F165.4), a batch
 * of its calls at a time, some of them above the place: the call it opened at stays at the top, and a block
 * the person has scrolled to stays where they have it.
 */

import { beforeEach, expect, test } from 'vitest';
import { commands, page, userEvent } from 'vitest/browser';
import { readerOf } from '@/testing/drawer';
import { SPICES } from '@/testing/reader';

/** The texts of the calls `calls` of the conversation's, as of the batches that have come. */
const batchOf = (...calls: number[]) => new Map([...SPICES.texts].filter(([call]) => calls.includes(call)));

/** That the place `now` comes to stand where it `stood`, to the pixel, and has not moved two frames later. */
async function stands(now: () => number, stood: number): Promise<void> {
  await expect.poll(() => Math.abs(now() - stood)).toBeLessThanOrEqual(1);
  await new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)));
  expect(Math.abs(now() - stood)).toBeLessThanOrEqual(1);
}

beforeEach(async () => {
  await page.viewport(1600, 420);
  await commands.desktopScreen();
});

test('The call the reader opened at stands at the top as the texts of the calls before it come, and its results with them', async () => {
  const reader = await readerOf({ selection: { call: 5, from: 'drawer' }, texts: batchOf(5, 6), busy: true });
  await expect.element(reader.texts('Call 5')).toBeVisible();
  expect(reader.texts('Call 3').query()).toBeNull();

  await reader.draw({ texts: SPICES.texts, busy: false });

  await expect.element(reader.texts('Call 3')).toBeInTheDocument();
  await stands(() => reader.beginsAt('Call 5'), 0);
  expect(reader.selected()).toEqual({ lines: ['Call 5'], bars: ['Call 5'] });
  // Its result is of the call before it, whose texts came later.
  expect(reader.results(reader.texts('Call 3')).elements()).toHaveLength(1);
});

test('The block at the top, in the middle of a call, stays where the person has it as the call’s first result comes above it with the calls before', async () => {
  const reader = await readerOf({ selection: { call: 3, from: 'drawer' }, texts: batchOf(3, 4), busy: true });
  const third = reader.texts('Call 3');
  await expect.element(reader.texts('Call 4')).toBeInTheDocument();
  expect(reader.selected().bars).toEqual(['Call 3']);
  expect(reader.texts('Call 2').query()).toBeNull();
  expect(reader.results(third).query()).toBeNull();
  const tool = () => reader.fromTop(reader.tools(third));
  const opened = tool();
  await userEvent.wheel(reader.conversation, { delta: { y: 40 } });
  await expect.poll(tool).toBe(opened - 40);

  await reader.draw({ texts: SPICES.texts, busy: false });

  await expect.element(reader.results(third)).toBeInTheDocument();
  await stands(tool, opened - 40);
});
