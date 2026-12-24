/**
 * How a project's standing reads (STATUS-4), and how a work item's session does: its one line on the
 * timeline (F26.1, F26.2), its session log's tail (F69.2) and a job's button (F59.1), each from the
 * session as the API gives it; and what a usage halt says it does (F135.6). The line itself is
 * src/components/timeline/work-line.browser.test.tsx's, and a session that moves live the specs' of
 * tests/work/.
 */

import { describe, expect, test } from 'vitest';
import type { components } from '@/lib/api/generated/types';
import { wordsText } from '@/lib/chat/tools';
import { conditionLine, jobForm, jobHaltLabel, projectStatusLine, sessionLogTail, stepReading, workLine } from '@/lib/utils/status-labels';
import { PILOT, work } from '@/testing/timeline';

type Work = ReturnType<typeof work>;
type CurrentLine = NonNullable<Work['current_line']>;
type Condition = components['schemas']['ConditionsSchema.6c014b4.ConditionSchema'];

const ME: NonNullable<Work['stopped_by']> = { kind: 'person', handle: 'ada', name: 'Ada Example', initials: 'AE', avatar_slot: 1 };
const AT = '2026-10-20T09:20:00Z';
const stopped = (over: Partial<Work>) => work({ state: 'stopped', stopped_at: AT, ...over });

describe('A project’s plan', () => {
  const NONE = { done: 0, in_progress: [], total: 0 };

  test.each([
    ['nothing done', { done: 0, in_progress: [], total: 2 }, 'Not started', 'Not started'],
    ['no steps', NONE, 'Not started', 'Not started'],
    ['some done and none in progress', { done: 1, in_progress: [], total: 3 }, '1 of 3 done', '1 of 3 done'],
    ['one in progress', { done: 1, in_progress: ['Step b'], total: 3 }, 'Step b', 'Step b'],
    // The head names the first, ", …" after it; the tab every one, in the plan's order.
    ['two in progress', { done: 0, in_progress: ['Step a', 'Step c'], total: 3 }, 'Step a, …', 'Step a · Step c'],
    ['every step done', { done: 2, in_progress: [], total: 2 }, 'All steps done', 'All steps done'],
  ])('with %s reads in the head and on the tab', (_, progress, head, tab) => {
    const { text, more } = stepReading(progress);
    expect(`${text}${more ? ', …' : ''}`).toBe(head);
    expect(projectStatusLine({ state: 'open', finished_at: null, progress })).toEqual({ text: tab, at: null });
  });

  test('is no part of a draft’s tab', () => {
    expect(projectStatusLine({ state: 'draft', finished_at: null, progress: NONE })).toEqual({ text: 'Draft', at: null });
  });
});

describe('A work item’s line', () => {
  const lineOf = (state: CurrentLine['state'], over: Partial<CurrentLine> = {}) =>
    workLine(work({ current_line: { state, since: AT, text: null, step: null, agent: null, task: null, ...over } }));

  test('says why the gate holds its start, a slot with how many run', () => {
    const held = (over: Partial<Work>) => workLine(work({ state: 'held', environment: null, started_at: null, ...over }));
    const waiting = (phase: string) => ({ kind: 'cue', activity: { kind: 'waiting', phase }, step: null, detail: null });
    expect(held({ held_reason: 'controller_unreachable' })).toEqual(waiting('Waiting for the controller'));
    expect(held({ held_reason: 'slot', held_running: 3 })).toEqual(waiting('Waiting for a slot · 3 running'));
    expect(held({ held_reason: 'store_update' })).toEqual(waiting('Waiting for Pilot’s update'));
    expect(held({ held_reason: 'five_hour_halt' })).toEqual(waiting('Halted at the five-hour limit'));
  });

  test('reads “Paused” while it is idle under its project’s pause, its nudge owed', () => {
    expect(workLine(work({ state: 'idle', nudge_owed: true, held_reason: 'paused' }))).toMatchObject({ kind: 'cue', activity: { phase: 'Paused' } });
    expect(workLine(work({ state: 'idle' }))).toBeNull();
  });

  test('says what its run waits on once the model ended its turn on a command it left in the background, and the command’s description, with no time', () => {
    expect(lineOf('background', { task: { type: 'local_bash', description: 'Wait for the nightly import' } })).toEqual({
      kind: 'cue',
      activity: { kind: 'waiting', phase: 'Waiting on a background command' },
      step: null,
      detail: 'Wait for the nightly import',
    });
    // Past the command's notification.
    expect(lineOf('thinking')).toEqual({ kind: 'cue', activity: { kind: 'thinking', phase: 'Thinking' }, step: null, detail: null });
  });

  test('says that its environment restarts under the turn', () => {
    expect(lineOf('starting', { text: 'example-1 is restarting…' })).toMatchObject({ activity: { kind: 'starting', phase: 'example-1 is restarting' }, detail: null });
  });

  test.each<[tool: string, input: Record<string, unknown> | null, words: string]>([
    ['Edit', null, 'Editing'],
    ['Edit', { file_path: '/work/Example/README.md', old_string: 'Example', new_string: 'Sample' }, 'Editing …/Example/README.md'],
    // No search pattern is drawn before the call's line gives one.
    ['Grep', null, 'Searching for'],
    ['Grep', { pattern: 'badge' }, 'Searching for “badge”'],
    // An MCP call asks its server, named as configured, the tool named while its input streams in, its environment once it has come.
    ['mcp__kubecoder-fleet__get_environment', null, 'Asking kubecoder-fleet get environment'],
    ['mcp__kubecoder-fleet__get_environment', { name: 'example-1' }, 'Asking kubecoder-fleet get environment · example-1'],
    // The run's own progress calls, on Pilot's server, have words of their own.
    ['mcp__pilot__set_progress', null, 'Publishing its steps'],
    ['mcp__pilot__set_progress_step', { code: 'a', state: 'done' }, 'Moving a step'],
    // A tool it has no words for is used by its name.
    ['Skill', { skill: 'survey' }, 'Using Skill'],
    // An agent is started, its type unknown while its input streams in.
    ['Task', null, 'Starting an agent'],
  ])('names the call it runs, %s given %o: by its running verb alone while its input streams in, its target once its line arrives', (tool, input, words) => {
    const line = lineOf('working', { step: { tool, input } });
    expect(line).toMatchObject({ kind: 'cue', activity: { kind: 'tool' }, detail: null });
    expect(wordsText((line as Extract<typeof line, { kind: 'cue' }>).step!)).toBe(words);
  });

  test.each<[string, Partial<Work>, cause: string | null]>([
    ['by a person', { stopped_by: ME }, null],
    ['as its environment stopped', { stopped_cause: 'environment_stopped' }, 'example-1 was stopped'],
    ['as its environment settled in error', { stopped_cause: 'environment_error' }, 'example-1 is in error'],
  ])('stopped %s reads “Stopped · <time>”, and a stop made elsewhere names its cause', (_, over, cause) => {
    expect(workLine(stopped(over))).toEqual({ kind: 'stopped', text: 'Stopped', at: AT, cause });
  });

  test('a failed start and a turn ended in error read “Failed” with the error', () => {
    const refused = 'Cannot write /work/Example/survey.md back because it is a folder';
    expect(workLine(work({ state: 'failed', environment: null, error: refused }))).toEqual({ kind: 'failed', error: refused });
    expect(workLine(work({ state: 'failed', error: 'The model is overloaded.' }))).toEqual({ kind: 'failed', error: 'The model is overloaded.' });
  });
});

describe('A session log’s tail', () => {
  test.each<[string, Partial<Work>, text: string]>([
    ['its environment stopped under the turn', { stopped_cause: 'environment_stopped' }, 'example-1 was stopped'],
    ['its environment in error under the turn', { stopped_cause: 'environment_error' }, 'example-1 is in error'],
    ['its held start stopped by you', { stopped_by: ME }, 'Stopped by you'],
    ['Pilot’s stop for its store’s update', { stopped_by: PILOT, stopped_cause: 'store_update' }, 'Stopped by Pilot for its update'],
  ])('names %s, at the stop', (_, over, text) => {
    expect(sessionLogTail(stopped(over), 'ada', '2026-10-20T09:21:00Z')).toEqual({ mark: 'stopped', text, at: AT });
  });

  test('reads “Failed” and “The turn ended” at the turn’s end, and is none while a turn runs', () => {
    expect(sessionLogTail(work({ state: 'failed', error: 'The model is overloaded.' }), 'ada', AT)).toEqual({ mark: 'failed', text: 'Failed', at: AT });
    expect(sessionLogTail(work({ state: 'idle' }), 'ada', AT)).toEqual({ mark: 'ended', text: 'The turn ended', at: AT });
    for (const state of ['held', 'starting', 'running'] as const) expect(sessionLogTail(work({ state }), 'ada', AT), state).toBeNull();
  });
});

test('a job of Pilot’s under the store’s update is under way on its item while it is held, and stopped, its button saying so, once Pilot stopped it', () => {
  expect(jobForm(work({ pilots_own: true, state: 'held', held_reason: 'store_update' }))).toBe('running');
  const form = jobForm(stopped({ pilots_own: true, stopped_by: PILOT, stopped_cause: 'store_update' }));
  expect(form).toBe('stopped');
  expect(jobHaltLabel(form as 'stopped')).toBe('Stopped');
});

test.each<[string, Partial<Condition>, title: string, used: string]>([
  ['the week’s', { code: 'week_halt', share: 0.92 }, 'Work items have been halted at the week’s usage limit', '92% of the week’s quota is used.'],
  [
    'the five-hour',
    { code: 'five_hour_halt', share: 0.8 },
    'Work items have been halted at the five-hour usage limit',
    '80% of the five-hour window’s quota is used.',
  ],
])('%s halt whose setting is no new work says that no work item starts, and nothing of the running ones', (_, over, title, used) => {
  const halt: Condition = { code: 'week_halt', setting: 'no_new_work', share: null, since: AT, stale: false, taken_at: AT, offer: null, target: null, ...over };
  expect(conditionLine(halt, new Date(AT).toDateString())).toMatchObject({
    title,
    detail: `${used} No work item starts until a reading puts it under the limit; chats and Pilot’s own jobs go on.`,
  });
});
