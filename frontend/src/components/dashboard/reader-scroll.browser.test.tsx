/**
 * The reader goes to the call selected (F165.6; use-reader-scroll.ts): the conversation to where it begins
 * and the rail to its line, at every press on it, one on the call selected already too, but the box it was
 * pressed in, which stays where the person has it; and there it stands as the drawer takes another width and
 * its texts wrap to more lines. The chart's half is rows-chart-selected.browser.test.tsx's.
 */

import { expect, test } from 'vitest';
import { commands, page } from 'vitest/browser';
import { dragLine, readerOf } from '@/testing/drawer';

/** The next two frames, in which what follows a scroll or a press has moved. */
const frames = () => new Promise((drawn) => requestAnimationFrame(() => requestAnimationFrame(drawn)));

/** The conversation whole in the drawer at half of a window of `height`, too low for it, and what its tests do in it. */
async function opened(height = 420) {
  await page.viewport(2000, height);
  await commands.desktopScreen();
  const reader = await readerOf();
  await expect.element(reader.bar('Call 7')).toBeInTheDocument();
  /** Where the call named `name` begins comes to stand `under` pixels under the conversation's top, to the pixel. */
  const begins = (name: string, under: number) => expect.poll(() => Math.abs(reader.beginsAt(name) - under)).toBeLessThanOrEqual(1);
  return {
    ...reader,
    begins,
    /** The conversation scrolled so that the call named `name` begins there. */
    readAt: async (name: string, under: number) => {
      reader.conversation.element().scrollTop += reader.beginsAt(name) - under;
      await begins(name, under);
    },
    press: (name: string) => reader.figures(reader.bar(name)).filter({ hasText: 'Cost' }).click(),
    /** The rail scrolled to its end, the line of the call named `name` out of sight. */
    railAway: async (name: string) => {
      await frames();
      reader.rail.element().scrollTop = 1_000;
      expect(reader.inSight(reader.line(name))).toBe(false);
    },
    height: (name: string) => (reader.texts(name).element() as HTMLElement).offsetHeight,
  };
}

const both = (name: string) => ({ lines: [name], bars: [name] });

test('A call selected on the rail, by its bar and in the chart is marked on both; the conversation goes to it but where its bar was pressed, and its line comes into sight', async () => {
  // Too low for the rail too.
  const reader = await opened(220);
  expect(reader.selected()).toEqual({ lines: [], bars: [] });

  await reader.line('Call 5').click();
  expect(reader.selected()).toEqual(both('Call 5'));
  await reader.begins('Call 5', 0);

  // Further down the conversation than its top.
  await reader.readAt('Call 3', 90);
  await reader.railAway('Call 3');
  await reader.press('Call 3');
  expect(reader.selected()).toEqual(both('Call 3'));
  await reader.begins('Call 3', 90);
  expect(reader.inSight(reader.line('Call 3'))).toBe(true);
  expect(reader.moves.select.mock.calls).toEqual([
    [5, 'rail'],
    [3, 'bar'],
  ]);

  await reader.railAway('Call 1');
  await reader.draw({ selection: { call: 1, from: 'chart' } });
  expect(reader.selected()).toEqual(both('Call 1'));
  await reader.begins('Call 1', 0);
  expect(reader.inSight(reader.line('Call 1'))).toBe(true);
});

test('A press on the call selected already goes to it again, on its line and in the chart; by its bar the conversation stays', async () => {
  const reader = await opened();
  await reader.line('Call 5').click();
  await reader.begins('Call 5', 0);

  await reader.readAt('Call 5', 150);
  await reader.line('Call 5').click();
  await reader.begins('Call 5', 0);

  await reader.readAt('Call 5', 60);
  await reader.press('Call 5');
  await frames();
  await reader.begins('Call 5', 60);

  await reader.readAt('Call 5', 150);
  await reader.draw({ selection: { call: 5, from: 'chart' } });
  await reader.begins('Call 5', 0);
  expect(reader.selected()).toEqual(both('Call 5'));
});

test('The call selected stands where the person has it as the drawer takes another width, on the rail and by its bar selected', async () => {
  const reader = await opened();
  await reader.line('Call 4').click();
  await reader.begins('Call 4', 0);

  // Narrower, the texts above it wrap to more lines.
  const above = reader.height('Call 3');
  await dragLine(reader.divider, 330);
  await expect.poll(() => reader.height('Call 3')).toBeGreaterThan(above);
  await reader.begins('Call 4', 0);

  await reader.readAt('Call 4', 120);
  await reader.press('Call 4');
  await dragLine(reader.divider, -330);
  await expect.poll(() => reader.height('Call 3')).toBe(above);
  await reader.begins('Call 4', 120);
  expect(reader.selected()).toEqual(both('Call 4'));
});
