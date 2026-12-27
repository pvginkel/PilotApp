/**
 * The timeline's rows (F9): the step dividers and what a run of work items does to them, and where a
 * conversation (F150.24) and the archive question (F5.6) stand among the lines; and the items the
 * urgent banner names (F10.2). The day dividers are tests/timeline/timeline.spec.ts's, the banner
 * itself timeline-urgent.browser.test.tsx's.
 */

import { describe, expect, test } from 'vitest';
import { placedOf, rowsOf, urgentIn } from '@/components/timeline/rows';
import type { TimelineConversation, TimelineItem } from '@/hooks/use-timeline';
import { conversation, item, work } from '@/testing/timeline';

const BUILD = { id: 'build', title: 'Build the card' };
const SHIP = { id: 'ship', title: 'Ship it' };

const notice = (title: string, step: TimelineItem['step'] = null) => item({ id: title, title, kind: 'notice', step });
const run = (title: string, step: TimelineItem['step'] = null) => item({ id: title, title, kind: 'work', form: 'work', step, work: work() });
/** One of Pilot's jobs, which is no line. */
const job = (title: string) => item({ id: title, title, kind: 'work', form: 'work', work: work({ pilots_own: true }) });
const talk = (title: string, before: string | null = null) => conversation({ id: title, title, before });

/** The rows but the day dividers, each as its type and its words. */
function read(items: TimelineItem[], conversations: TimelineConversation[] = [], question: string | null = null) {
  return rowsOf(placedOf(items, conversations, question).rows).flatMap((row) => {
    switch (row.type) {
      case 'day':
        return [];
      case 'step':
        return [['step', row.title]];
      case 'item':
        return [['item', row.item.title]];
      case 'conversation':
        return [['conversation', row.conversation.title]];
    }
  });
}

describe('The step dividers', () => {
  test('start where the step changes, titled by the plan; an item serving none starts none', () => {
    expect(read([notice('Built one', BUILD), notice('Aside'), notice('Built two', BUILD), notice('Shipped', SHIP)])).toEqual([
      ['step', 'Build the card'],
      ['item', 'Built one'],
      ['item', 'Aside'],
      ['item', 'Built two'],
      ['step', 'Ship it'],
      ['item', 'Shipped'],
    ]);
  });

  test('a run of work items stands under its last member’s, placed before the run, with none between its members', () => {
    expect(read([notice('Built one', BUILD), run('Building', BUILD), run('Shipping', SHIP), notice('Shipped', SHIP)])).toEqual([
      ['step', 'Build the card'],
      ['item', 'Built one'],
      ['step', 'Ship it'],
      ['item', 'Building'],
      ['item', 'Shipping'],
      ['item', 'Shipped'],
    ]);
  });
});

describe('A conversation', () => {
  test('stands where it opened among the rows, starting no step divider and ending no step, and splitting a run of work items it stands in', () => {
    // The second between two lines of one step: the line after it starts no step divider.
    const conversations = [talk('Is the build green?', 'Shipping'), talk('Is it out yet?', 'Shipped')];
    expect(read([notice('Built one', BUILD), run('Building', BUILD), run('Shipping', SHIP), notice('Shipped', SHIP)], conversations)).toEqual([
      ['step', 'Build the card'],
      ['item', 'Built one'],
      ['item', 'Building'],
      ['conversation', 'Is the build green?'],
      ['step', 'Ship it'],
      ['item', 'Shipping'],
      ['conversation', 'Is it out yet?'],
      ['item', 'Shipped'],
    ]);
  });

  test('placed before one of Pilot’s jobs, which is no line, stands where the job falls among the lines, and a line that comes later comes in under it', () => {
    const items = [notice('Which lake?'), job('Deciding what is next')];
    const conversations = [talk('Which lake did we pick?', 'Deciding what is next')];
    const placed = [
      ['item', 'Which lake?'],
      ['conversation', 'Which lake did we pick?'],
    ];
    expect(read(items, conversations)).toEqual(placed);
    expect(read([...items, notice('Later')], conversations)).toEqual([...placed, ['item', 'Later']]);
  });

  test('on a finished project, opened before the finish, stands at the rows’ end; opened after it, under the archive question', () => {
    const question = item({ id: 'question', kind: 'archive_question', title: 'Archive the project?' });
    const conversations = [talk('Are we done?', 'question'), talk('Anything left?')];
    const placed = placedOf([notice('News'), question], conversations, 'question');
    expect(placed.rows).toEqual([
      { type: 'item', item: notice('News') },
      { type: 'conversation', conversation: conversations[0] },
    ]);
    expect(placed.under).toEqual([conversations[1]]);
  });
});

test('an earlier finish’s archive question stands in its place among the items, none under the end, once a Finish and archive placed no other', () => {
  const kept = item({ id: 'question', kind: 'archive_question', title: 'Archive the project?', done: { at: '2026-10-20T10:00:00Z', by: null, cause: 'answered', undo: false } });
  const items = [notice('News'), kept, notice('Reopened')];
  expect(placedOf(items, [], null)).toEqual({ rows: items.map((each) => ({ type: 'item', item: each })), under: [] });
});

test('the banner names no urgent item while Pilot works on it, and names it once Pilot’s pass on it ends', () => {
  const pitch = item({ id: 'pitch', kind: 'document', title: 'Where do we pitch?', urgent: true });
  const passing = { ...pitch, pilots_work: { doing: 'pre_ruling', work: { id: 'pass', title: 'Pre-ruling the pitch' }, pulse: true, asked_in: null } } satisfies TimelineItem;
  expect(urgentIn([passing], null)).toEqual([]);
  expect(urgentIn([pitch], null)).toEqual([pitch]);
});
