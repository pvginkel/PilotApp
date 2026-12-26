/**
 * What a session's log says of a document its run registered whose read at the run's end failed
 * (F85.1): a notice of the file and why, at the end of the run's last turn. That it joins an open
 * log is tests/work/registered.spec.ts's.
 */

import { expect, test } from 'vitest';
import { buildChatView } from '@/lib/chat/view';
import { ended, recordsOf, said, server } from '@/testing/chat-lines';

test('a read that failed at the run’s end stands at the end of the turn that ended before it, naming the file and why', () => {
  const path = '/work/Example/survey.md';
  const records = recordsOf(said('The survey is written.'), ended(), server({ type: 'read-failed', item: 'survey', path, reason: 'there is no such file' }, null));
  const [turn, ...others] = buildChatView('work-1', records, { running: false }).flatMap((shown) => (shown.kind === 'turn' ? [shown.turn] : []));
  expect(others).toEqual([]);
  expect(turn!.steps.map((step) => (step.kind === 'text' || step.kind === 'notice' ? [step.kind, step.text] : []))).toEqual([
    ['text', 'The survey is written.'],
    ['notice', `Could not read ${path} because there is no such file`],
  ]);
});
