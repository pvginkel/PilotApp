/** Which sections of a document stand collapsed, Pilot's answer in them (F31.5); a section as it is drawn, opened and folded is document-settled.browser.test.tsx's. */

import { describe, expect, test } from 'vitest';
import { isSettled, piecesOf } from '@/components/timeline/sections';
import { isAnswered, type Block, type BodyPart, type TimelineUser } from '@/hooks/use-timeline';
import { block, PILOT } from '@/testing/timeline';

const ME: TimelineUser = { kind: 'person', handle: 'ada', name: 'Ada Example', initials: 'AE', avatar_slot: 1 };
const AT = '2026-10-20T09:00:00Z';

const under = (heading: string) => ({ section: { heading } });
const TENT = block({ id: 'D1', answer: 'Dome', by: PILOT, at: AT, note: 'Rain is forecast.' });
const PITCH = block({ id: 'Q1', kind: 'question', answer: 'Lake Garda', by: PILOT, at: AT });
const BIKES = block({ id: 'D3', answer: 'deferred', deferral: { to: 'plan', title: null }, by: PILOT, at: AT });
const VAN = block({ id: 'A1', kind: 'action' });

const prose = (markdown: string, section: string | null = null): BodyPart => ({ type: 'prose', markdown, section });
const asked = (each: Block): BodyPart => ({ type: 'block', block: each });

/** A body's pieces while no section is opened and Pilot's work holds none. */
const drawn = (body: BodyPart[]) => piecesOf(body, (each) => (isSettled(each) ? 'collapsed' : null));
/** A body drawn part by part, as it is. */
const asItIs = (body: BodyPart[]) => body.map((part, index) => ({ type: 'part', part, index, headed: false }));

describe('A section', () => {
  test('is settled while its answer is Pilot’s, a deferral included, and never again once a person replaced it', () => {
    const tent = { ...TENT, ...under('Which tent?') };
    expect(isSettled(tent)).toBe(true);
    expect(isSettled({ ...PITCH, ...under('Where do we pitch?') })).toBe(true);
    expect(isSettled({ ...BIKES, ...under('How many bikes?') })).toBe(true);

    const replaced = { ...tent, answer: 'Tunnel', by: ME };
    expect(isSettled(replaced)).toBe(false);
    const body = [prose('## Which tent?\n\nThe forecast says rain.\n', 'D1'), asked(replaced)];
    expect(drawn(body)).toEqual(asItIs(body));
  });

  test('draws as any block where it is no settled one: before every heading, two blocks under one, a person’s answer', () => {
    const van = { ...VAN, ...under('Book the van'), done: 'Done', by: ME, at: AT };
    const body = [asked(TENT), prose('## Two asks\n'), asked(PITCH), asked(BIKES), prose('## Book the van\n', 'A1'), asked(van)];
    expect(drawn(body)).toEqual(asItIs(body));
    for (const each of [TENT, PITCH, BIKES, van]) expect(isSettled(each)).toBe(false);
  });

  test('draws as an open block where Pilot’s mark has no answer', () => {
    const unanswered = { ...TENT, ...under('Which tent?'), answer: null };
    const body = [prose('## Which tent?\n', 'D1'), asked(unanswered), prose('## Book the van\n', 'A1'), asked({ ...VAN, ...under('Book the van') })];
    expect(drawn(body)).toEqual(asItIs(body));
    expect(isAnswered(unanswered)).toBe(false);
  });
});
