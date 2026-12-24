/** The working cue's words of a turn whose environment restarts under it (F71); the other phases, as a turn goes through them, are the chat's and the session log's specs'. */

import { expect, test } from 'vitest';
import { activityOf } from '@/lib/chat/activity';
import { buildChatView, type TurnView } from '@/lib/chat/view';
import { atRecord, recordsOf, said, server } from '@/testing/chat-lines';

const turnsOf = (...entries: Parameters<typeof recordsOf>): TurnView[] =>
  buildChatView('chat-1', recordsOf(...entries)).flatMap((item) => (item.kind === 'turn' ? [item.turn] : []));
const cueOf = (turn: TurnView | undefined) => activityOf(turn!, null, 'Waiting for Pilot');

test('an environment restarting under the turn is said in the cue, and the turn carries on in a new session as the next, that one ended, not stopped', () => {
  const restarting = [said('Looking at the stylesheets.'), server({ type: 'restarting', text: 'example-1 is restarting…' })];
  expect(cueOf(turnsOf(...restarting)[0])).toEqual({ kind: 'starting', phase: 'example-1 is restarting' });

  const [left, carriedOn, ...others] = turnsOf(...restarting, { kind: 'claude', turn: 2, raw_offset: 0, payload: said('There are two stylesheets.') });
  expect(others).toEqual([]);
  expect(left).toMatchObject({ steps: [{ kind: 'text', text: 'Looking at the stylesheets.' }], state: 'done', endedAt: atRecord(2) });
  expect(carriedOn).toMatchObject({ steps: [{ kind: 'text', text: 'There are two stylesheets.' }], state: 'running' });
  expect(cueOf(carriedOn)).toEqual({ kind: 'working', phase: 'Working' });
});
