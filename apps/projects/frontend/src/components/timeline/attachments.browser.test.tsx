/**
 * The attachments hung on an item (F17.5, F36): a chip each on an open one and in its opened
 * document, a long title cut short inside it on a phone; on a done line an indicator, the one
 * attachment's clip opening it, several's documents icon a menu of them (F13.6).
 */

import type { ReactNode } from 'react';
import { describe, expect, test } from 'vitest';
import { page, type Locator } from 'vitest/browser';
import { Attachments } from '@/components/timeline/attachments';
import { Item } from '@/components/timeline/item';
import type { TimelineItem } from '@/hooks/use-timeline';
import { boxOf } from 'pilot-ui/testing/boxes';
import { mount } from '@/testing/mount';
import { AT_PROJECT, OnTimeline } from '@/testing/on-timeline';
import { attachment, done, item } from '@/testing/timeline';
import { writes } from '@/testing/writes';

const LONG = attachment('Architecture decision record: an event-sourced timeline with append-only versions per turn');

const lineOf = (which: TimelineItem) => <Item key={which.id} item={which} fresh={false} flash={false} onFlashed={() => undefined} writes={writes()} />;

/** A text cut short, or a pane that scrolls sideways. */
const overflows = (locator: Locator) => locator.element().scrollWidth > locator.element().clientWidth;

/** A part lies on the screen, its left edge to its right. */
function onScreen(part: Locator) {
  expect(boxOf(part).left).toBeGreaterThanOrEqual(0);
  expect(boxOf(part).right).toBeLessThanOrEqual(window.innerWidth);
}

test('a done line carries its indicator: one attachment’s clip opens it, several’s documents icon a menu of them', async () => {
  const [notes, lake, route] = ['Tent notes', 'Lake map', 'Route map'].map(attachment);
  const one = item({ id: 'one', title: 'Which tent?', done: done(), attachments: [notes] });
  const several = item({ id: 'several', kind: 'question', title: 'Where do we pitch?', done: done(), attachments: [lake, route] });
  const none = item({ id: 'none', kind: 'notice', title: 'Nothing attached', done: done({ cause: 'marked' }) });
  const screen = await mount(<OnTimeline>{[one, several, none].map(lineOf)}</OnTimeline>);
  const within = (id: string) => {
    const root = screen.css(`[data-item-id="${id}"]`);
    return {
      line: root.getByTestId('timeline.line'),
      chips: root.getByTestId('timeline.attachment'),
      clip: root.getByTestId('timeline.line.attachment'),
      files: root.getByTestId('timeline.line.attachments'),
      entries: root.getByTestId('timeline.line.attachments.item'),
      menu: root.getByTestId('timeline.line.attachments.menu'),
    };
  };
  const [first, second, third] = ['one', 'several', 'none'].map(within);

  await expect.element(first.clip).toBeVisible();
  await expect.element(first.clip).toHaveAttribute('title', 'Open the attachment: Tent notes');
  for (const absent of [first.chips, first.files, second.chips, second.clip, third.chips, third.clip, third.files]) {
    await expect.element(absent).not.toBeInTheDocument();
  }
  await expect.element(third.line).toBeVisible();

  const address = screen.getByTestId('address');
  await first.clip.click();
  await expect.element(address).toHaveTextContent(`${AT_PROJECT}/items/one/attachments/${notes.id}`);

  await expect.element(second.files).toHaveAttribute('title', '2 attachments');
  await second.files.click();
  await expect.element(second.entries).toHaveLength(2);
  expect(second.entries.elements().map((entry) => entry.textContent)).toEqual(['Lake map', 'Route map']);
  await second.entries.nth(1).click();
  await expect.element(second.menu).not.toBeInTheDocument();
  await expect.element(address).toHaveTextContent(`${AT_PROJECT}/items/several/attachments/${route.id}`);
});

describe('On a phone', () => {
  const trip = item({ kind: 'document', title: 'The trip', attachments: [LONG] });

  test.each<{ where: string; drawn: ReactNode; pane: string }>([
    {
      where: 'an item',
      pane: '.feed',
      drawn: (
        <OnTimeline>
          <article className="item open">
            <div className="item-body">
              <Attachments item={trip} />
            </div>
          </article>
        </OnTimeline>
      ),
    },
    {
      where: 'a document’s card',
      pane: '.feed',
      drawn: (
        <OnTimeline>
          <article className="item open">
            <div className="item-body">
              <div className="doc-card">
                <Attachments item={trip} />
              </div>
            </div>
          </article>
        </OnTimeline>
      ),
    },
    {
      where: 'the opened document',
      pane: '.sheet-body',
      drawn: (
        <OnTimeline>
          <div className="sheet">
            <div className="scroll-frame">
              <div className="sheet-body scroll-view">
                <div className="column">
                  <Attachments item={trip} inDocument />
                </div>
              </div>
            </div>
          </div>
        </OnTimeline>
      ),
    },
  ])('a long title is cut short inside its chip on $where, which does not scroll sideways', async ({ drawn, pane }) => {
    await page.viewport(390, 844);
    const screen = await mount(drawn);
    const chip = screen.getByTestId('timeline.attachment');

    await expect.element(chip).toBeVisible();
    await expect.element(chip).toHaveAttribute('title', LONG.title);
    onScreen(chip);
    // Its clip stands at its start, the title cut short inside it.
    expect(boxOf(chip.css('.icon')).left).toBeGreaterThanOrEqual(boxOf(chip).left);
    expect(overflows(chip)).toBe(false);
    expect(overflows(chip.css('.name'))).toBe(true);
    expect(overflows(screen.css(pane))).toBe(false);
  });

  test('a done line’s menu of attachments stands on the screen under its button, a long title cut short and every entry in sight', async () => {
    await page.viewport(390, 844);
    const screen = await mount(<OnTimeline>{lineOf(item({ done: done(), attachments: [LONG, attachment('Short')] }))}</OnTimeline>);
    const button = screen.getByTestId('timeline.line.attachments');
    const menu = screen.getByTestId('timeline.line.attachments.menu');
    const entries = screen.getByTestId('timeline.line.attachments.item');

    await button.click();
    await expect.element(entries).toHaveLength(2);
    onScreen(menu);
    const [long, short] = [entries.nth(0), entries.nth(1)];
    await expect.element(long).toHaveTextContent(LONG.title);
    await expect.element(short).toHaveTextContent('Short');
    for (const entry of [long, short]) onScreen(entry);
    await expect.element(long.css('.name')).toHaveAttribute('title', LONG.title);
    expect(overflows(long.css('.name'))).toBe(true);
    expect(overflows(short.css('.name'))).toBe(false);
    expect(boxOf(menu).top).toBeGreaterThanOrEqual(boxOf(button).bottom);
    expect(overflows(screen.css('.feed'))).toBe(false);
  });
});
