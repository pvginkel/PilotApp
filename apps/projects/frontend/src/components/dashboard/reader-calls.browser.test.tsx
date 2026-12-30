/**
 * The calls of the conversation the reader shows, as they are drawn (F165.3): the rail's lines under
 * their days and their long waits, and each call's bar, its figures and what went wrong, which
 * reader.test.ts has the words of; the line that says where the reader stops short of the end; and the
 * rail giving way to the conversation in a narrow drawer.
 */

import { beforeEach, describe, expect, test } from 'vitest';
import { commands, page } from 'vitest/browser';
import { textsOf } from 'pilot-ui/testing/boxes';
import { stopClock } from 'pilot-ui/testing/clock';
import { dragLine, readerOf } from '@/testing/drawer';
import { conversation, SPICES } from '@/testing/reader';

describe('A conversation’s calls', () => {
  beforeEach(() => {
    stopClock('2026-11-22T22:00:00Z');
  });

  test('stand on the rail, a line a call with its time, what it did, its signs and its cost, under their day and with a wait of more than an hour between two; nothing is said where there is nothing to say', async () => {
    const reader = await readerOf();

    await expect.element(reader.line('Call 1')).toHaveTextContent('09:31Read list.md$0.22');
    expect(textsOf(reader.days)).toEqual(['Thu 12 Nov']);
    expect(textsOf(reader.waits)).toEqual(['1 h 3 min']);
    expect(reader.signs(reader.line('Call 4'))).toEqual(['Compaction', 'Cache miss']);
    expect(reader.signs(reader.line('Call 6'))).toEqual(['Cache miss', 'Wait past the cache\'s lifetime']);
    for (const none of [reader.startedBy, reader.unread, reader.stopped]) expect(none.query()).toBeNull();
    expect(reader.selected()).toEqual({ lines: [], bars: [] });
  });

  test('have each a bar with its figures, one that waited for nothing without the wait, and what went wrong with its detail, the wait past the cache’s lifetime told by the line over the bar alone', async () => {
    const reader = await readerOf();

    await expect.element(reader.bars).toHaveLength(7);
    expect(textsOf(reader.figures(reader.bar('Call 1')))).toEqual(['Cost $0.22', 'Took 13s', 'Context 22k', 'Output 280']);
    expect(reader.wrongs(reader.bar('Call 6'))).toEqual(['Cache miss: $0.24, ttl']);
  });

  test('past what the reader holds are said not to be shown, those it holds standing with their cost', async () => {
    const reader = await readerOf({ calls: conversation(SPICES.calls.calls.slice(0, 3), 7) });

    await expect.element(reader.stopped).toHaveTextContent('Only the first 3 of its 7 calls are shown');
    await expect.element(reader.facts).toMatchTextContent(/^7 calls · \$0\.31 in the first 3 · /);
    expect(reader.lines.elements()).toHaveLength(3);
    expect(reader.bars.elements()).toHaveLength(3);
  });
});

test('The rail gives way to the conversation in a drawer near its least width', async () => {
  await page.viewport(1600, 300);
  await commands.desktopScreen();
  const reader = await readerOf();
  await expect.element(reader.rail).toBeVisible();

  await dragLine(reader.divider, 330);
  await expect.element(reader.divider).toHaveAttribute('aria-valuenow', '470');
  await expect.element(reader.rail).toBeVisible();

  await dragLine(reader.divider, 20);
  await expect.element(reader.divider).toHaveAttribute('aria-valuenow', '450');
  await expect.element(reader.rail).not.toBeVisible();
  await expect.element(reader.bar('Call 1')).toBeVisible();
});
