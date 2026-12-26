/** What "N open above" counts of a timeline (F11, F94.5); the count as the timeline is scrolled is src/components/timeline/timeline-urgent.browser.test.tsx's. */

import { describe, expect, test } from 'vitest';
import { isActionable, type TimelineItem, type TimelineUser } from '@/hooks/use-timeline';
import { item, work } from '@/testing/timeline';

const BEN: TimelineUser = { kind: 'person', handle: 'ben', name: 'Ben Example', initials: 'BE', avatar_slot: 2 };
const DONE: NonNullable<TimelineItem['done']> = { at: '2026-10-20T10:00:00Z', by: null, cause: 'answered', undo: true };

const wait = (over: Partial<TimelineItem> = {}) =>
  item({
    kind: 'card_wait',
    form: 'wait',
    title: 'The shed’s card',
    wait: { cards: ['PL-7'], states: ['Done'], due_at: null, firings: [], note: null, request: { label: 'Check now', open: true, refusal: null } },
    ...over,
  });
const working = (over: Parameters<typeof work>[0]) => item({ kind: 'work', form: 'work', title: 'Surveying the shed', work: work(over) });
const debriefed = (over: Partial<TimelineItem> = {}) => item({ kind: 'debrief_notice', form: 'debrief_notice', title: null, debriefs: [], ...over });
/** The job after an answer, or after a wait's firing, whose turn ended in error, its Retry offered. */
const failedJob: TimelineItem['job'] = {
  id: '00000000-0000-4000-8000-0000000000f1',
  title: 'Deciding what is next',
  work: work({ state: 'failed', pilots_own: true, error: 'The model is overloaded.' }),
};

describe('An item can be acted on', () => {
  test.each<[string, TimelineItem]>([
    ['a notice that is not urgent', item({ kind: 'notice', title: 'The bikes are in' })],
    ['another member’s item', item({ kind: 'question', title: 'Which bike?', for_user: BEN })],
    ['stopped work', working({ state: 'stopped', stopped_at: '2026-10-20T10:00:00Z', stopped_by: BEN })],
    ['a debrief’s notice, which waits on nobody, until it is read', debriefed()],
    ['a done line, its job’s Retry offered', item({ kind: 'question', title: 'Which lake?', done: DONE, job: failedJob })],
    ['a wait, its job’s Retry offered', wait({ job: failedJob })],
  ])('while it is %s', (_, each) => {
    expect(isActionable(each)).toBe(true);
  });

  test.each<[string, TimelineItem]>([
    ['work that runs', working({ state: 'running' })],
    ['a wait', wait()],
    ['a debrief’s notice once read', debriefed({ done: { ...DONE, cause: 'marked' } })],
    ['a done line', item({ kind: 'question', title: 'Which lake?', done: DONE })],
    ['an item Pilot is working on', item({ kind: 'document', title: 'Where do we pitch?', pilots_work: { doing: 'pre_ruling', work: null, pulse: true, asked_in: null } })],
  ])('never while it is %s', (_, each) => {
    expect(isActionable(each)).toBe(false);
  });
});
