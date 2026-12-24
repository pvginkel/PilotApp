/**
 * A reply's step lines in the Chat tab (decisions 3 and 4), as the session log draws them too: a
 * tool call's line in one colour, a failed one red throughout, with its code — a command without a
 * description, a path, a glob — in the mono face, a search's pattern in its quotes, a command's
 * description standing alone, without the verb, and an agent's description before its type (C4).
 * The words of every other call, running and done (W2), and an MCP server's calls counted under its
 * name are src/lib/chat/tools.test.ts's. A run of calls is one line whose failures are a count, the
 * one red in it (C3). The icons' places, a run's box, the moment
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
});
