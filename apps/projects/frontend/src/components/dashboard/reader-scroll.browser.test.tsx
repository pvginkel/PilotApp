/**
 * The reader goes to the call selected (F165.6; use-reader-scroll.ts): the conversation to where it begins
 * and the rail to its line, at every press on it, one on the call selected already too, but the box it was
 * pressed in, which stays where the person has it; and there it stands as the drawer takes another width and
 * its texts wrap to more lines. In a page that is hidden it goes there as the page is shown. The chart's half is rows-chart-selected.browser.test.tsx's.
 */

import { describe, expect, test } from 'vitest';
import { commands, page } from 'vitest/browser';
import { hidePage, showPage } from 'pilot-ui/testing/hiding';
import { dragLine, readerOf } from '@/testing/drawer';
import { SPICES } from '@/testing/reader';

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

describe('In a page hidden and shown again', () => {
  /** That the place `now` stands where it `stood`, to the pixel, two frames later too. */
  const stands = async (now: () => number, stood: number) => {
    await expect.poll(() => Math.abs(now() - stood)).toBeLessThanOrEqual(1);
    await frames();
    expect(Math.abs(now() - stood)).toBeLessThanOrEqual(1);
  };
  /** How far under the rail's top the line of the call named `name` stands. */
  const onRail = (reader: Awaited<ReturnType<typeof readerOf>>, name: string) => reader.line(name).element().getBoundingClientRect().top - reader.rail.element().getBoundingClientRect().top;

  test('the block read stands where the person has it, the texts above it come meanwhile and the window another', async () => {
    const reader = await opened();
    await reader.draw({ texts: new Map([...SPICES.texts].filter(([call]) => call >= 4)) });
    // What the agent says in the call begins under its bar, and is the place read then.
    const says = () => reader.fromTop(reader.texts('Call 4').css('.rd-says'));
    reader.conversation.element().scrollTop += says() - 60;
    await frames();
    const stood = says();
    expect(stood).toBeCloseTo(60, 0);

    await hidePage();
    await reader.draw({ texts: SPICES.texts });
    await page.viewport(1700, 420);
    await commands.desktopScreen();
    await showPage();

    await expect.element(reader.texts('Call 3')).toBeInTheDocument();
    await stands(says, stood);
  });

  test('a scroll whose event comes after the hiding is the person’s still: the conversation stands where it went, and the rail has the line of the call read', async () => {
    const reader = await opened(220);
    await reader.line('Call 2').click();
    await reader.begins('Call 2', 0);
    await frames();
    expect(reader.inSight(reader.line('Call 7'))).toBe(false);

    reader.conversation.element().scrollTop += reader.beginsAt('Call 7');
    await hidePage();
    await showPage();

    await stands(() => reader.beginsAt('Call 7'), 0);
    await expect.poll(() => reader.inSight(reader.line('Call 7'))).toBe(true);
  });

  test('the rail follows a scroll that the page was hidden right after', async () => {
    const reader = await opened(220);
    const box = reader.conversation.element();
    // After the reader's own listener, and before the frame it asked for.
    const hidden = new Promise((done) => box.addEventListener('scroll', () => done(hidePage()), { once: true }));
    box.scrollTop += reader.beginsAt('Call 7');
    await hidden;
    expect(reader.rail.element().getClientRects()).toHaveLength(0);

    await showPage();
    await expect.poll(() => reader.inSight(reader.line('Call 7'))).toBe(true);
    await stands(() => reader.beginsAt('Call 7'), 0);
  });

  test('a call selected meanwhile is gone to, the last of two alone', async () => {
    const reader = await opened(220);
    await reader.line('Call 2').click();
    await hidePage();
    await reader.draw({ selection: { call: 7, from: 'chart' } });
    await reader.draw({ selection: { call: 5, from: 'chart' } });
    await showPage();

    expect(reader.selected()).toEqual(both('Call 5'));
    await stands(() => reader.beginsAt('Call 5'), 0);
    expect(reader.inSight(reader.line('Call 5'))).toBe(true);
  });

  test('a call selected meanwhile, and let go of again, is not', async () => {
    const reader = await opened(220);
    await reader.line('Call 2').click();
    await hidePage();
    await reader.draw({ selection: { call: 7, from: 'chart' } });
    await reader.draw({ selection: null });
    await showPage();

    expect(reader.selected()).toEqual({ lines: [], bars: [] });
    await stands(() => reader.beginsAt('Call 2'), 0);
  });

  test('a conversation whose calls come meanwhile opens at the call selected as on a page in sight', async () => {
    const at = { selection: { call: 5, from: 'drawer' }, calls: undefined } as const;
    await page.viewport(2000, 220);
    await commands.desktopScreen();
    const inSight = await readerOf(at);
    await inSight.draw({ calls: SPICES.calls });
    await stands(() => inSight.beginsAt('Call 5'), 0);
    // In the rail's middle, where one selected on it later would be just in sight.
    const stood = onRail(inSight, 'Call 5');
    await inSight.unmount();

    const reader = await readerOf(at);
    await hidePage();
    // Another one first: the reader opens at the last as at the only one.
    await reader.draw({ calls: SPICES.calls, selection: { call: 3, from: 'drawer' } });
    await reader.draw({ selection: { ...at.selection } });
    await showPage();
    await stands(() => reader.beginsAt('Call 5'), 0);
    expect(onRail(reader, 'Call 5')).toBeCloseTo(stood, 0);
  });

  test('a rail that the narrow drawer leaves out owes nothing: a call selected in the chart leaves it at its top, the drawer wide again', async () => {
    const reader = await opened(220);
    await dragLine(reader.divider, 640);
    await expect.poll(() => reader.rail.element().getClientRects().length).toBe(0);
    await hidePage();
    await reader.draw({ selection: { call: 7, from: 'chart' } });
    await showPage();
    await stands(() => reader.beginsAt('Call 7'), 0);
    await reader.draw({ selection: { call: 6, from: 'chart' } });
    await stands(() => reader.beginsAt('Call 6'), 0);

    await dragLine(reader.divider, -640);
    await expect.poll(() => reader.rail.element().getClientRects().length).toBe(1);
    await stands(() => reader.beginsAt('Call 6'), 0);
    expect(reader.rail.element().scrollTop).toBe(0);
    expect(reader.inSight(reader.line('Call 6'))).toBe(false);
  });
});
