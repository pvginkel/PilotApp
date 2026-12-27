/** What a document's screens read from its item (F24, D026): whether it leaves a card, what its card counts, whether it reads *Unsent*, and an unanswered block's line in *Send answers*' dialog. */

import { describe, expect, test } from 'vitest';
import { askOf, countsOf, isCard, isUnsent, recommendationOf, recommendedWords } from '@/components/timeline/document-state';
import { DEFERRED, type Block, type TimelineItem, type TimelineUser } from '@/hooks/use-timeline';
import { block, item, option, PILOT } from '@/testing/timeline';

const AT = '2026-10-20T09:00:00Z';
const ADA: TimelineUser = { kind: 'person', handle: 'ada', name: 'Ada Example', initials: 'AE', avatar_slot: 1 };

const TENT = block({ options: [option('Dome', { recommended: true }), option('Tunnel')] });
const STOVE = block({ id: 'D2', options: [option('Gas'), option('Wood')] });
const PITCH = block({ id: 'Q1', kind: 'question', default: 'Lake Garda' });
const VAN = block({ id: 'A1', kind: 'action' });
const BIKES = block({ id: 'D3', answer: DEFERRED, deferral: { to: 'plan', title: null }, by: PILOT, at: AT });

const asking = (blocks: Block[], over: Partial<TimelineItem> = {}) =>
  item({ kind: 'document', body: blocks.map((each) => ({ type: 'block', block: each })), ...over });

test('a document over about 150 words does not stand inline, and a review is a card however short', () => {
  expect(isCard(asking([TENT, PITCH], { word_count: 160 }))).toBe(true);
  expect(isCard(asking([TENT, PITCH], { word_count: 43 }))).toBe(false);
  expect(isCard(item({ kind: 'review', word_count: 4 }))).toBe(true);
});

describe('A document reads Unsent', () => {
  test('once it has an answer, a person’s or Pilot’s, or an action’s Done', () => {
    expect(isUnsent(asking([{ ...TENT, answer: 'Dome', by: ADA, at: AT }, PITCH]))).toBe(true);
    expect(isUnsent(asking([{ ...TENT, answer: 'Dome', by: PILOT, at: AT }, PITCH]))).toBe(true);
    expect(isUnsent(asking([TENT, { ...VAN, done: AT, by: ADA, at: AT }]))).toBe(true);
  });

  test.each([
    { what: 'a deferral alone', which: asking([BIKES, PITCH]) },
    { what: 'a recommendation', which: asking([TENT, PITCH]) },
    { what: 'a held save', which: asking([TENT, PITCH], { concept: true }) },
  ])('not for $what', ({ which }) => {
    expect(isUnsent(which)).toBe(false);
  });
});

test('a card counts what the person has still to answer or answered, by kind, apart from what Pilot settled and what it deferred', () => {
  const counts = { decision: 2, question: 1, action: 1, settled: 0, deferred: 1 };
  expect(countsOf(asking([TENT, STOVE, PITCH, VAN, BIKES]))).toEqual(counts);
  expect(countsOf(asking([{ ...TENT, answer: 'Dome', by: ADA, at: AT }, STOVE, PITCH, VAN, BIKES]))).toEqual(counts);
  expect(countsOf(asking([TENT, { ...PITCH, answer: 'Lake Garda', by: PILOT, at: AT }]))).toEqual({
    decision: 1,
    question: 0,
    action: 0,
    settled: 1,
    deferred: 0,
  });
});

test('a proposal and a confirmation are named in the dialog by what Agree and Yes do', () => {
  const named = (each: Block) => [askOf(each), recommendedWords(each, recommendationOf(each)!)];
  expect(named(block({ proposal: 'Take the dome' }))).toEqual(['Decision', 'Agree: Take the dome']);
  expect(named(block({ id: 'C1', confirmation: true, proposal: 'Book the van' }))).toEqual(['Confirm', 'Yes: Book the van']);
});
