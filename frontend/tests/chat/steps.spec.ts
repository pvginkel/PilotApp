/**
 * A reply's step lines in the Chat tab (decisions 3 and 4), as the session log draws them too: a
 * tool call's line in one colour, a failed one red throughout, with its code — a command without a
 * description, a path, a glob — in the mono face, a search's pattern in its quotes, a command's
 * description standing alone, without the verb, and an agent's description before its type (C4);
 * a call that is no status on its own by the verb it is given, running and done, a call on Pilot's
 * own server by its verb, a worker's progress calls among them, any other MCP call asking its
 * server, named as configured, a tool with no words of its own used by its name, an agent with no
 * description started (W2). A run of calls is one line whose failures are a count, the one red in
 * it (C3), an MCP server's calls counted under its name. The icons' places, a run's box, the moment
 * a run's line holds its words and a call's spinner are src/components/chat/reply-steps.browser.test.tsx's.
 */

import type { Locator, Page } from '@playwright/test';
import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';

// Invented lines in `claude`'s shapes (backend/tests/fixtures/raw/), each naming its conversation.
const CONVERSATION = '4f1c8a2e-7b3d-4e9f-a6c5-1d8e2b7f3a90';
const line = (value: object) => JSON.stringify({ ...value, session_id: CONVERSATION });
const text = (id: string, words: string) =>
  line({ type: 'assistant', message: { id: `msg_${id}`, content: [{ type: 'text', text: words }] }, parent_tool_use_id: null });
const toolUse = (id: string, name: string, input: object) =>
  line({ type: 'assistant', message: { id: `msg_${id}`, content: [{ type: 'tool_use', id, name, input }] }, parent_tool_use_id: null });
const toolResult = (id: string, content: string, isError = false) =>
  line({
    type: 'user',
    message: { role: 'user', content: [{ tool_use_id: id, type: 'tool_result', content, is_error: isError }] },
    parent_tool_use_id: null,
  });

const colour = (part: Locator) => part.evaluate((element) => getComputedStyle(element).color);

/** The run's own line, the button over its calls. */
const headOf = (run: Locator) => run.getByRole('button').first();

/** The mouse away from the lines, so that no line takes its hover's colour. */
const away = (page: Page) => page.mouse.move(0, 0);

test.describe('A reply’s step lines', () => {
  test('are one colour, a failed call red throughout and a run’s failures a red count alone; code in the mono face, a description without the verb, an agent’s before its type', { tag: '@core' }, async ({
    page,
    people,
    projects,
    controller,
    timeline,
    chat,
    chats,
  }) => {
    const me = await people.signIn();
    const project = await projects.make({ name: makeUnique('Steps'), members: [me.handle!] });
    await timeline.open(project);
    const { session } = await chats.start(project, 'Where does the cue live?');
    await controller.play(chats.store, session, [
      text('look', 'Looking.'),
      toolUse('read', 'Read', { file_path: '/work/Example/README.md' }),
      toolResult('read', '# Example'),
      toolUse('tests', 'Bash', { command: 'pnpm test', description: 'Run the backend tests' }),
      toolResult('tests', 'Passed.'),
      toolUse('status', 'Bash', { command: 'git status --short\ngit log -1' }),
      toolResult('status', 'M a.ts'),
      toolUse('grep', 'Grep', { pattern: 'cue', path: '/work/Example/src/chat' }),
      toolResult('grep', 'No such directory.', true),
      toolUse('glob', 'Glob', { pattern: 'src/**/*.css' }),
      toolResult('glob', 'src/a.css'),
      text('found', 'It is in the chat.'),
      toolUse('agent', 'Agent', { subagent_type: 'Explore', description: 'Find the cue', prompt: 'Find it.' }),
    ]);

    const run = chat.root.getByTestId('chat.run');
    const head = headOf(run);
    await expect(head).toHaveText('Read a file, ran 2 commands, searched 2 times · 5 steps · 1 failed');
    const failed = run.getByTestId('chat.run.failed');
    await expect(failed).toHaveText('1 failed');
    await expect(chat.root.getByTestId('chat.agent')).toHaveText('Find the cue · Explore agent');

    await head.click();
    const tools = run.getByTestId('chat.tool');
    await expect(tools).toHaveText([
      'Read …/Example/README.md',
      'Run the backend tests',
      'Ran git status --short',
      'Searched for “cue” in …/src/chat — failed',
      'Listed src/**/*.css',
    ]);
    const mono = tools.locator('.mono');
    await expect(mono).toHaveText(['…/Example/README.md', 'git status --short', '…/src/chat', 'src/**/*.css']);
    await expect(mono.first()).toHaveCSS('font-family', /monospace/);
    await expect(tools.nth(1).locator('.mono')).toHaveCount(0);

    await away(page);
    const muted = await colour(tools.first().getByRole('button'));
    const red = await colour(tools.nth(3).getByRole('button'));
    expect(red).not.toBe(muted);
    // The code takes its line's colour, on the red line too.
    expect(await colour(mono.first())).toBe(muted);
    expect(await colour(tools.nth(3).locator('.mono'))).toBe(red);
    // The run's line keeps the usual colour; its count of failures alone is red.
    expect(await colour(head)).toBe(muted);
    expect(await colour(failed)).toBe(red);
  });

  test('words a call that is no status on its own by the verb it is given, running and done: a call on Pilot’s own server by its verb, a worker’s progress calls among them, any other MCP call asks its server, named as configured, a tool with no words of its own is used by its name, an agent with no description is started', async ({
    people,
    projects,
    controller,
    timeline,
    chat,
    chats,
  }) => {
    const me = await people.signIn();
    const project = await projects.make({ name: makeUnique('Words'), members: [me.handle!] });
    await timeline.open(project);
    const { session } = await chats.start(project, 'What runs?');
    const tools = chat.root.getByTestId('chat.tool');
    const calls: [string, string, object, string, string][] = [
      [
        'fleet',
        'mcp__kubecoder-fleet__start_session',
        { name: 'example-1' },
        'Asking kubecoder-fleet start session · example-1',
        'Asked kubecoder-fleet start session · example-1',
      ],
      ['tracker', 'mcp__youtrack__get_issue', { id: 'EX-1' }, 'Asking youtrack get issue', 'Asked youtrack get issue'],
      ['add', 'mcp__pilot__add_item', { kind: 'notice' }, 'Adding an item', 'Added an item'],
      ['cancel', 'mcp__pilot__cancel_ask', { item: 'invented', for: 'ada' }, 'Calling off an ask', 'Called off an ask'],
      ['writer', 'mcp__pilot__ask_writer', { item: 'invented' }, 'Asking the writer', 'Asked the writer'],
      ['register', 'mcp__pilot__register_document', { path: '/work/invented.md' }, 'Registering a document', 'Registered a document'],
      ['note', 'mcp__pilot__note', { item: 'invented', block: 'invented/D1', text: 'Invented.' }, 'Writing a note', 'Wrote a note'],
      ['alert', 'mcp__pilot__alert', { item: 'invented', text: 'Invented.', awaits: 'other/Q1' }, 'Raising an alert', 'Raised an alert'],
      ['researches', 'mcp__pilot__add_researches', { item: 'invented', blocks: ['other/Q1'] }, 'Naming blocks to a work item', 'Named blocks to a work item'],
      // A call of Pilot's with no words of its own reads by its tool's name.
      ['unworded', 'mcp__pilot__invented_tool', {}, 'Using invented_tool', 'Used invented_tool'],
      ['steps', 'mcp__pilot__set_progress', { steps: [] }, 'Publishing its steps', 'Published its steps'],
      ['step', 'mcp__pilot__set_progress_step', { code: 'a', state: 'done' }, 'Moving a step', 'Moved a step'],
      ['skill', 'Skill', { skill: 'survey' }, 'Using Skill', 'Used Skill'],
      // An agent's card heads its steps with its call's words done, its spinner saying that it runs.
      ['agent', 'Agent', { subagent_type: 'Explore', prompt: 'Find it.' }, 'Started the Explore agent', 'Started the Explore agent'],
    ];
    for (const [id, name, input, running, done] of calls) {
      await controller.play(chats.store, session, [text(`before_${id}`, `Next: ${id}.`), toolUse(id, name, input)]);
      await expect(tools.last()).toHaveText(running);
      await controller.play(chats.store, session, [toolResult(id, 'Done.')]);
      await expect(tools.last()).toHaveText(done);
    }
    await expect(tools.first().locator('.mono')).toHaveText('example-1');
    await controller.finish(chats.store, session, 'success', 'Done.');
  });

  test('counts a run’s MCP calls by their server, each under its name as configured, and Pilot’s own by what they did', async ({
    people,
    projects,
    controller,
    timeline,
    chat,
    chats,
  }) => {
    const me = await people.signIn();
    const project = await projects.make({ name: makeUnique('Servers'), members: [me.handle!] });
    await timeline.open(project);
    const { session } = await chats.start(project, 'What changed?');
    const calls: [string, string, object][] = [
      ['file_a', 'mcp__gitblit__read_file', { path: 'a.md' }],
      ['issue', 'mcp__youtrack__get_issue', { id: 'EX-1' }],
      ['file_b', 'mcp__gitblit__read_file', { path: 'b.md' }],
      ['readme', 'Read', { file_path: '/work/Example/README.md' }],
      ['fleet', 'mcp__kubecoder-fleet__get_environment', { name: 'example-1' }],
      ['steps', 'mcp__pilot__set_progress', { steps: [] }],
      ['step', 'mcp__pilot__set_progress_step', { code: 'a', state: 'done' }],
      ['writer', 'mcp__pilot__ask_writer', { item: 'invented' }],
    ];
    await controller.play(
      chats.store,
      session,
      calls.flatMap(([id, name, input]) => [toolUse(id, name, input), toolResult(id, 'Done.')]),
    );
    await controller.finish(chats.store, session, 'success', 'Done.');
    await expect(headOf(chat.root.getByTestId('chat.run'))).toHaveText(
      'Used gitblit 2 times, used youtrack once, read a file, used kubecoder-fleet once, updated its steps 2 times, changed the record · 8 steps',
    );
  });
});
