/** Which confirmations carry the auto pilot mark (F4.4); the mark as it is drawn is tests/timeline/autopilot-mark.spec.ts's. */

import { expect, test } from 'vitest';
import { autopilotMayTake } from '@/components/timeline/may-take';
import { block, item } from '@/testing/timeline';

test('auto pilot may take a confirmation of an open item, and none of an item closed unanswered', () => {
  const push = block({
    id: 'C1',
    confirmation: true,
    proposal: 'Push the release to production',
    because: { code: 'auto-pilot-off', name: 'Auto pilot is off', description: 'Pilot takes it under auto pilot.', asks_under_autopilot: false },
  });
  const release = item({ kind: 'document', title: 'The release', body: [{ type: 'block', block: push }] });
  expect(autopilotMayTake(release, push, true)).toBe(true);

  const closed = item({ ...release, done: { at: '2026-10-20T10:00:00Z', by: null, cause: 'finished', undo: false } });
  expect(autopilotMayTake(closed, push, true)).toBe(false);
});
