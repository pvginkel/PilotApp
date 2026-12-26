/**
 * Where an address of a project lands (F185.6) that names what is gone, or nothing (F186.5), by what
 * the server read of it: a removed task's and a struck note's the plan alone, an ask's the draft
 * dropped the draft, an item's nowhere, each with its toast's words; and an address by an item's id
 * the timeline, which says itself that it has no such item (timeline-landing.browser.test.tsx). The
 * toast on the page, the address left as it stands, and where one lands that names a thing are
 * tests/projects/landing.spec.ts's; what the server reads is the backend's suite's.
 */

import { expect, test } from 'vitest';
import { DRAFT_BLOCK, landingAt } from '@/hooks/use-landing';
import { readOf, thing } from '@/testing/things';

const [ITEM, TASK, NOTE] = ['items/$itemId', 'plan/$taskId', 'plan/notes/$noteId'].map((path) => `/_shell/projects/$address/${path}`);
const PLAN_ALONE = { step: null, note: null };

test.each([
  ['a removed task', TASK, {}, thing('task', 'plan/t1-pitch-the-tent', 'Pitch the tent', { gone: true }), { plan: PLAN_ALONE, gone: 'That task is no longer in the plan' }],
  ['no task', TASK, {}, null, { plan: PLAN_ALONE, gone: 'That task is no longer in the plan' }],
  ['a struck note', NOTE, {}, thing('note', 'plan/notes/n1-pegs', 'Pegs', { gone: true }), { plan: PLAN_ALONE, gone: 'That note is gone: it was struck from the plan' }],
  ['no item', ITEM, { itemId: '99' }, null, { gone: 'That item is not on the project’s timeline' }],
  [
    'an ask the draft dropped',
    DRAFT_BLOCK,
    { blockId: 'D1-where-do-we-sleep' },
    thing('block', 'project/blocks/D1', 'D1', { gone: true, block: { id: 'D1', kind: null, confirmation: false } }),
    { draftBlock: 'D1', gone: 'That block is no longer in its document' },
  ],
])('An address that names %s lands on the plan or the draft alone, or nowhere, and its toast says what is gone', (_, route, params, named, landing) => {
  const read = readOf(named);
  expect(landingAt(route!, params, undefined, read, false)).toEqual({ ...landing, pending: false, read });
});

test('An address by an item’s id lands on the timeline at it, whatever its read says', () => {
  const itemId = crypto.randomUUID();
  const read = readOf(null);
  expect(landingAt(ITEM!, { itemId }, undefined, read, false)).toMatchObject({ itemId, pending: false, read });
  expect(landingAt(ITEM!, { itemId }, undefined, read, false).gone).toBeUndefined();
});
