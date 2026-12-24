/**
 * A session's records as the chat and a session log show them, where what counts is the records'
 * order: what a turn waits on once the model ended its own turn on a command it left in the
 * background, how a turn ends that was never sent or failed, and where the server's word on a file
 * and an effect of a call stand. The same drawn live, from the server's stream, is
 * tests/work/session-log/turns.spec.ts's and tests/chat/chat-tab/chat-tab.spec.ts's.
 */

import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, test } from 'vitest';
import { activityOf } from '@/lib/chat/activity';
import type { ClaudeLine } from '@/lib/chat/claude-lines';
import type { ChatRecord, Effect } from '@/lib/chat/records';
import { buildChatView, isRunning, type Step, type ToolCallView, type TurnView } from '@/lib/chat/view';
import { answered, atRecord, called, ended, recordsOf, said, sent, server, turnOf } from '@/testing/chat-lines';

const FIXTURES = join(import.meta.dirname, '../../../../backend/tests/fixtures/raw');

/** An invented turn's lines by the model's turns in it, each ending on `claude`'s own `result` line. */
function modelTurns(name: string): ClaudeLine[][] {
  const turns: ClaudeLine[][] = [[]];
  for (const written of readFileSync(join(FIXTURES, `${name}.jsonl`), 'utf8').split('\n').filter((line) => line !== '')) {
    const line = JSON.parse(written) as ClaudeLine;
    turns.at(-1)!.push(line);
    if (line.type === 'result') turns.push([]);
  }
  return turns.filter((turn) => turn.length > 0);
}

const callsIn = (turn: TurnView): ToolCallView[] => turn.steps.flatMap((step) => (step.kind === 'tool' ? [step.call] : []));
const textsIn = (turn: TurnView): string[] => turn.steps.flatMap((step) => (step.kind === 'text' ? [step.text] : []));
/** The cue of the turn in flight, nothing streaming in. */
const cueOf = (turn: TurnView) => activityOf(turn, null, 'Waiting for Pilot');
const turnsOf = (records: ChatRecord[], { running = true } = {}): TurnView[] =>
  buildChatView('chat-1', records, { running }).flatMap((item) => (item.kind === 'turn' ? [item.turn] : []));

describe('A turn whose model ended its own turn on a command in the background', () => {
  test('waits on it from the end of the model’s turn, its call reading as running, until its notification; the worker’s nudge and the model’s answer to it leave both', () => {
    const [yielded, nudged, delivered] = modelTurns('turn_background') as [ClaudeLine[], ClaudeLine[], ClaudeLine[]];
    const UNDER_WAY = 'The import is under way; I will carry on once it is done.';
    const waiting = { kind: 'waiting', phase: 'Waiting on a background command · Wait for the nightly import', since: atRecord(yielded.length) };

    const left = turnOf(yielded);
    expect(textsIn(left)).toEqual([UNDER_WAY]);
    expect(cueOf(left)).toEqual(waiting);
    // The call has its result, that the command runs in the background, and reads as running.
    expect(callsIn(left).map((call) => [call.input.description, call.result !== undefined, isRunning(call)])).toEqual([['Wait for the nightly import', true, true]]);

    const nudge = turnOf([...yielded, ...nudged]);
    expect(textsIn(nudge)).toEqual([UNDER_WAY, 'WAITING']);
    expect(cueOf(nudge)).toEqual(waiting);
    expect(callsIn(nudge).map(isRunning)).toEqual([true]);

    // The command's notification ends the wait and the call's run; the model carries on.
    const told = turnOf([...yielded, ...nudged, ...delivered.slice(0, 2)]);
    expect(cueOf(told)).toEqual({ kind: 'working', phase: 'Working' });
    expect(callsIn(told).map(isRunning)).toEqual([false]);
    expect(textsIn(turnOf([...yielded, ...nudged, ...delivered])).at(-1)).toBe('The import is done.');
  });

  test('waits on a command its call did not put in the background, moved there at its timeout, as on one put there, until its notification', () => {
    const task = { task_id: 't0example2', tool_use_id: 'toolu_import' };
    // `claude` starts the command's task in the foreground, moves it at the timeout, and answers the call.
    const moved: ClaudeLine[] = [
      called('toolu_import', 'Bash', { command: 'scripts/import.sh', description: 'Run the import', timeout: 5000 }),
      { type: 'system', subtype: 'task_started', ...task, description: 'Run the import', is_backgrounded: false, task_type: 'local_bash' },
      { type: 'system', subtype: 'task_updated', task_id: task.task_id, patch: { is_backgrounded: true } },
      answered('toolu_import', 'Command did not complete within its 5s timeout and was moved to the background (ID: t0example2).'),
      said('The import runs on.'),
    ];
    // The model still works: its turn has not ended.
    expect(cueOf(turnOf(moved)).phase).toBe('Working');

    const left: ClaudeLine[] = [...moved, { type: 'result', subtype: 'success', is_error: false, result: 'The import runs on.' }];
    expect(cueOf(turnOf(left))).toEqual({ kind: 'waiting', phase: 'Waiting on a background command · Run the import', since: atRecord(left.length) });

    expect(cueOf(turnOf([...left, { type: 'system', subtype: 'task_notification', ...task, status: 'completed' }])).phase).toBe('Working');
  });
});

describe('A turn’s end', () => {
  test('a message stopped before it was sent, its session still coming up, ends its turn stopped, with nothing of a reply', () => {
    const [turn, ...others] = turnsOf(recordsOf(sent('Survey the campsites.'), server({ type: 'stopped-unsent' })), { running: false });
    expect(others).toEqual([]);
    expect(turn).toMatchObject({ person: { message: 'Survey the campsites.' }, steps: [], state: 'interrupted', endedAt: atRecord(2) });
    expect(turn!.failure).toBeUndefined();
  });

  test('a held start stopped ends its turn stopped, and a Resume sends it again as the next, under that one', () => {
    const records = recordsOf(server({ type: 'stopped-unsent' }), server({ type: 'starting', text: 'Creating the session…' }, 2));
    const [stopped, resumed, ...others] = turnsOf(records);
    expect(others).toEqual([]);
    expect(stopped).toMatchObject({ turn: 1, state: 'interrupted', endedAt: atRecord(1) });
    expect(resumed).toMatchObject({ turn: 2, state: 'running' });
    expect(cueOf(resumed!)).toEqual({ kind: 'starting', phase: 'Creating the session' });
  });

  test('a turn ended in error fails with its reason', () => {
    const [turn] = turnsOf(recordsOf(said('Looking.'), ended({ isError: true, result: 'The model is overloaded.' })), { running: false });
    expect(turn).toMatchObject({ state: 'failed', failure: 'The model is overloaded.', endedAt: atRecord(2) });
  });
});

describe('The server’s word', () => {
  test('that the controller refused a document’s write-back stands at the end of the turn that ended before it, with the reason', () => {
    const path = '/work/Example/survey.md';
    const records = recordsOf(said('The survey is written.'), ended(), server({ type: 'write-back-refused', item: 'survey', path, reason: 'it is a folder' }, null));
    const [turn, ...others] = turnsOf(records, { running: false });
    expect(others).toEqual([]);
    expect(turn!.steps.map((step) => (step.kind === 'text' || step.kind === 'notice' ? [step.kind, step.text] : []))).toEqual([
      ['text', 'The survey is written.'],
      ['notice', `Could not write ${path} back because it is a folder`],
    ]);
    expect(turn).toMatchObject({ state: 'done', endedAt: atRecord(2) });
  });

  test('an effect of a call stands where the call ran, whether its record comes before the call’s line or after it, and one whose call no record shows where its record stands', () => {
    const effect = (toolUseId: string | null, verb: string, label: string) => server({ type: 'effect', toolUseId, effect: { verb, label } satisfies Effect });
    const words = ({ verb, label }: Effect) => `${verb} · ${label}`;
    /** The steps as they stand: a call by its effects, or by its name while it has none. */
    const shown = (step: Step): string => {
      if (step.kind === 'effect') return words(step.effect);
      if (step.kind === 'tool') return step.call.effects.length > 0 ? `${step.call.id}: ${step.call.effects.map(words).join(', ')}` : step.call.name;
      return step.kind === 'thinking' ? '' : step.text;
    };
    const stepsOf = (...entries: Parameters<typeof recordsOf>) => turnsOf(recordsOf(...entries))[0]!.steps.map(shown);

    // The call's line, then its effect.
    const register = [said('The survey is written.'), called('register', 'mcp__pilot__register_document', { path: '/work/Example/survey.md' })];
    expect(stepsOf(...register)).toEqual(['The survey is written.', 'mcp__pilot__register_document']);
    const registered = [...register, effect('register', 'Registered', 'inbox/1'), answered('register', '{"id": "survey"}')];
    expect(stepsOf(...registered)).toEqual(['The survey is written.', 'register: Registered · inbox/1']);

    // The effect, then its call's line: it stands in its record's place until the line takes it.
    const attached = [...registered, said('The notes go on the work item.'), effect('attach', 'Attached', 'camp-notes.txt')];
    expect(stepsOf(...attached).slice(2)).toEqual(['The notes go on the work item.', 'Attached · camp-notes.txt']);
    const taken = [...attached, called('attach', 'mcp__pilot__attach_file', { path: '/work/Example/camp-notes.txt' }), answered('attach', '{"ids": []}')];
    expect(stepsOf(...taken).slice(2)).toEqual(['The notes go on the work item.', 'attach: Attached · camp-notes.txt']);

    // A call whose client sent no tool-use id.
    expect(stepsOf(...taken, said('The route goes on the survey.'), effect(null, 'Attached', 'route.txt')).slice(4)).toEqual([
      'The route goes on the survey.',
      'Attached · route.txt',
    ]);
  });
});
