/**
 * A reply's step lines in the Chat tab (decisions 3 and 4): Claude's own lines, as its session streams
 * them, are a run of calls in one line, its failures a count (C3), and an agent's card. How the lines are
 * drawn, their colours, their code, their icons and their moments, is
 * src/components/chat/reply-steps.browser.test.tsx's and reply-steps-run.browser.test.tsx's, and the
 * words of each call src/lib/chat/tools.test.ts's.
 */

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

test.describe('A reply’s step lines', () => {
  test('stand for the calls Claude makes as its session streams: a run of them one line with its count of failures, which opens to each, and an agent’s its card', { tag: ['@core', '@live'] }, async ({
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
    await expect(run).toHaveText('Read a file, ran 2 commands, searched 2 times · 5 steps · 1 failed');
    await expect(chat.root.getByTestId('chat.agent')).toHaveText('Find the cue · Explore agent');
    await run.getByRole('button').click();
    await expect(run.getByTestId('chat.tool')).toHaveCount(5);
  });
});
