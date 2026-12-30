/** A settled section's line in an inline document (F31.5): its heading and its answer sharing a phone's width, and the link icon and Discuss at its end (F187.1, F187.2). */

import { expect, test, vi } from 'vitest';
import { page, userEvent, type Locator } from 'vitest/browser';
import { SettledLines } from '@/components/timeline/settled';
import type { Block } from '@/hooks/use-timeline';
import { boxOf } from 'pilot-ui/testing/boxes';
import { mount } from '@/testing/mount';
import { OnTimeline } from '@/testing/on-timeline';
import { block, PILOT } from '@/testing/timeline';

/** A question Pilot settled, under its heading. */
const settled = (heading: string, answer: string, over: Partial<Block> = {}) =>
  block({ kind: 'question', section: { heading }, answer, by: PILOT, at: '2026-10-20T09:00:00Z', ...over });

const listed = (blocks: Block[], discuss?: (link: string) => void) =>
  mount(
    <OnTimeline discuss={discuss}>
      <article className="item open">
        <div className="item-body">
          <div className="inline-doc">
            <SettledLines blocks={blocks} onOpen={() => undefined} button={() => () => undefined} />
          </div>
        </div>
      </article>
    </OnTimeline>,
  );

test('a settled line keeps the answer beside a heading wider than the line on a phone: a short answer whole, a long one sharing the line', async () => {
  await page.viewport(390, 844);
  const screen = await listed([
    settled('Which of the three campsites around the lake do we book for the second weekend of the trip?', 'Lake Garda', { id: 'Q1' }),
    settled(
      'Which of the two ferries across the lake do we take on the way back home on Sunday?',
      'The late ferry from Riva, which leaves after dinner and lands before midnight',
      { id: 'Q2' },
    ),
  ]);
  const lineAt = (id: string) => {
    const line = screen.css(`[data-section="${id}"]`);
    return { heading: line.getByTestId('timeline.settled.heading'), answer: line.getByTestId('timeline.settled.answer') };
  };
  const clipped = (part: Locator) => part.element().scrollWidth > part.element().clientWidth;

  const pitch = lineAt('Q1');
  await expect.element(pitch.answer).toHaveTextContent('Lake Garda');
  expect(clipped(pitch.heading)).toBe(true);
  expect(clipped(pitch.answer)).toBe(false);
  expect(boxOf(pitch.answer).width).toBeGreaterThan(0);

  // Both too long for the line, each keeps a fair part of it.
  const ferry = lineAt('Q2');
  expect(clipped(ferry.heading)).toBe(true);
  expect(clipped(ferry.answer)).toBe(true);
  const [heading, answer] = [boxOf(ferry.heading).width, boxOf(ferry.answer).width];
  expect(answer).toBeGreaterThan((heading + answer) / 3);
  expect(heading).toBeGreaterThan((heading + answer) / 3);
});

test('the link icon and Discuss stand at a settled line’s end, off a phone on its hover or keyboard focus, and its Discuss quotes the block', async () => {
  const LINK = 'https://pilot.example.com/projects/camping/items/2-packing/blocks/D1-which-stove';
  const discussed = vi.fn();
  const screen = await listed([settled('Which stove?', 'Gas', { id: 'D1', link: LINK })], discussed);
  const row = screen.css('.settled-row');
  const line = screen.getByTestId('timeline.settled.line');
  const link = screen.getByTestId('timeline.settled.link');
  const discuss = screen.getByTestId('timeline.settled.discuss');

  await expect.element(line).toBeVisible();
  for (const button of [link, discuss]) await expect.element(button).not.toBeVisible();
  await line.hover();
  for (const button of [link, discuss]) await expect.element(button).toBeVisible();
  expect(boxOf(link).right).toBeCloseTo(boxOf(discuss).left, 0);
  expect(boxOf(link).top).toBeCloseTo(boxOf(discuss).top, 0);
  expect(boxOf(discuss).right).toBeLessThanOrEqual(boxOf(row).right);
  expect(boxOf(discuss).top).toBeLessThan(boxOf(row).top + boxOf(row).height / 2);
  await expect.element(link).toHaveAttribute('data-link', LINK);

  await userEvent.unhover(line);
  await expect.element(link).not.toBeVisible();
  (line.element() as HTMLElement).focus();
  await expect.element(link).toBeVisible();
  for (const next of [link, discuss]) {
    await userEvent.tab();
    await expect.element(next).toHaveFocus();
  }
  await userEvent.keyboard('{Enter}');
  expect(discussed.mock.calls).toEqual([[LINK]]);
});
