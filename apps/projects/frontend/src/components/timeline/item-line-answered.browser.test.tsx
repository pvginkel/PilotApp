/** What a one-ask item's done line retells (F13.1): a person's answer and its note under the title, the other person's after their avatar, and nothing Pilot did. */

import { describe, expect, test } from 'vitest';
import type { Block, TimelineItem } from '@/hooks/use-timeline';
import { lineOf } from '@/testing/item-line';
import { ADA, BEN } from '@/testing/on-timeline';
import { block, done, item, option, PILOT } from '@/testing/timeline';

const AT = '2026-10-20T09:20:00Z';
const OPTIONS = [option('Dome', { text: 'up in five minutes' }), option('Tunnel')];
/** The item done, its one block as its answer left it. */
const closed = (over: Partial<TimelineItem>, answer: Partial<Block> = {}) => item({ body: [{ type: 'block', block: block({ options: OPTIONS, at: AT, ...answer }) }], done: done({ by: ADA }), ...over });

describe('A done line', () => {
  test('is its kind’s icon, its title and when it was done, your answer and its note under the title', async () => {
    const at = await lineOf(closed({}, { answer: 'Dome', note: 'Lighter to carry', by: ADA }));

    await expect.element(at.root).toHaveAttribute('data-state', 'done');
    expect(at.root.getByTestId('timeline.item.head').query()).toBeNull();
    await expect.element(at.icon.css('svg')).toHaveClass('lucide-message-circle-question');
    await expect.element(at.title).toHaveTextContent('Which tent?');
    await expect.element(at.time).toHaveTextContent('11:20');
    await expect.element(at.time).toHaveAttribute('title', 'Tuesday, 20 October 2026 at 11:20:00 CEST');
    await expect.element(at.said).toHaveTextContent('Dome · Lighter to carry');
    await expect.element(at.said.getByTestId('timeline.line.note').css('svg')).toHaveClass('lucide-sticky-note');
    expect(at.said.css('.avatar').query()).toBeNull();
  });

  test('of an action marked Done says only what was pasted back', async () => {
    const at = await lineOf(closed({ kind: 'action', title: 'Plug it in' }, { id: 'A1', kind: 'action', options: [], done: 'Done', note: 'It is plugged in.', by: ADA }));
    await expect.element(at.said).toHaveTextContent('It is plugged in.');
  });

  test('puts the other person’s avatar before their answer', async () => {
    const at = await lineOf(closed({}, { answer: 'Tunnel', by: BEN }));
    await expect.element(at.said).toHaveTextContent('BETunnel');
    await expect.element(at.said.css('.avatar')).toHaveAttribute('title', 'Ben Example');
  });

  test.each([
    { what: 'nothing Pilot did', which: closed({ done: done({ cause: 'settled', by: PILOT }) }, { answer: 'Dome', by: PILOT }), title: 'Which tent?' },
    {
      what: 'nothing of an ask Finish closed unanswered',
      which: closed({ kind: 'question', title: 'Which lake?', done: done({ cause: 'finished', by: ADA }) }, { id: 'Q1', kind: 'question', options: [], at: null }),
      title: 'Which lake?',
    },
  ])('retells $what', async ({ which, title }) => {
    const at = await lineOf(which);
    await expect.element(at.title).toHaveTextContent(title);
    expect(at.said.query()).toBeNull();
  });
});
