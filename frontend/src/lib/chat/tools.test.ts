/** A tool call's line in words, running and done, and a run of calls' (decision 3, D167); each as it is drawn is the chat's specs' and reply-steps.browser.test.tsx's. */

import { expect, test } from 'vitest';
import { summarizeRun, summarizeTool, wordsText } from '@/lib/chat/tools';

test.each<[name: string, input: Record<string, unknown>, running: string, done: string]>([
  // An MCP call that is not on Pilot's server asks its server, named as configured, for the environment it names.
  [
    'mcp__kubecoder-fleet__start_session',
    { name: 'example-1' },
    'Asking kubecoder-fleet start session · example-1',
    'Asked kubecoder-fleet start session · example-1',
  ],
  ['mcp__youtrack__get_issue', { id: 'EX-1' }, 'Asking youtrack get issue', 'Asked youtrack get issue'],
  ['mcp__pilot__add_item', { kind: 'notice' }, 'Adding an item', 'Added an item'],
  ['mcp__pilot__cancel_ask', { item: 'invented', for: 'ada' }, 'Calling off an ask', 'Called off an ask'],
  ['mcp__pilot__ask_writer', { item: 'invented' }, 'Asking the writer', 'Asked the writer'],
  ['mcp__pilot__register_document', { path: '/work/invented.md' }, 'Registering a document', 'Registered a document'],
  ['mcp__pilot__note', { item: 'invented', block: 'invented/D1', text: 'Invented.' }, 'Writing a note', 'Wrote a note'],
  ['mcp__pilot__alert', { item: 'invented', text: 'Invented.', awaits: 'other/Q1' }, 'Raising an alert', 'Raised an alert'],
  ['mcp__pilot__add_researches', { item: 'invented', blocks: ['other/Q1'] }, 'Naming blocks to a work item', 'Named blocks to a work item'],
  // A call of Pilot's with no words of its own reads by its tool's name.
  ['mcp__pilot__invented_tool', {}, 'Using invented_tool', 'Used invented_tool'],
  // A worker's progress calls, on Pilot's server too.
  ['mcp__pilot__set_progress', { steps: [] }, 'Publishing its steps', 'Published its steps'],
  ['mcp__pilot__set_progress_step', { code: 'a', state: 'done' }, 'Moving a step', 'Moved a step'],
  ['Skill', { skill: 'survey' }, 'Using Skill', 'Used Skill'],
  // An agent with no description is started.
  ['Agent', { subagent_type: 'Explore', prompt: 'Find it.' }, 'Starting the Explore agent', 'Started the Explore agent'],
])('%s is no status on its own: its line is the verb it is given, running and done', (name, input, running, done) => {
  const line = summarizeTool(name, input);
  expect([wordsText(line.running), wordsText(line.done)]).toEqual([running, done]);
});

test('the environment an MCP call names is the one part of its line that is code', () => {
  const code = summarizeTool('mcp__kubecoder-fleet__start_session', { name: 'example-1' }).done.filter((words) => words.code);
  expect(code).toEqual([{ text: 'example-1', code: true }]);
});

test('a run’s MCP calls are counted by their server, each under its name as configured, and Pilot’s own by what they did', () => {
  const calls = [
    'mcp__gitblit__read_file',
    'mcp__youtrack__get_issue',
    'mcp__gitblit__read_file',
    'Read',
    'mcp__kubecoder-fleet__get_environment',
    'mcp__pilot__set_progress',
    'mcp__pilot__set_progress_step',
    'mcp__pilot__ask_writer',
  ];
  expect(summarizeRun(calls.map((name) => summarizeTool(name, {})))).toBe(
    'Used gitblit 2 times, used youtrack once, read a file, used kubecoder-fleet once, updated its steps 2 times, changed the record',
  );
});
