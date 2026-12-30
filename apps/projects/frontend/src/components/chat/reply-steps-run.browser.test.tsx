/**
 * A run of calls opened, in a reply's step lines (reply-steps.tsx, tool-call.tsx): each call's own
 * words, the code in them, a path, a glob or a command with no description, in the mono face and its
 * line's colour, a command's description alone, without the verb, and a failed call red throughout;
 * the run's own line in the usual colour, its count of failures the one red in it (C3). An agent's
 * card has its description before its type (C4). A single call's colours, the run's box and its
 * moments are reply-steps.browser.test.tsx's.
 */

import { expect, test } from 'vitest';
import { userEvent, type Locator } from 'vitest/browser';
import { ReplySteps } from '@/components/chat/reply-steps';
import { textsOf } from 'pilot-ui/testing/boxes';
import { answered, called, said, turnOf } from '@/testing/chat';
import { computedColour } from 'pilot-ui/testing/colours';
import { mount } from '@/testing/mount';

const styleOf = (part: Locator) => getComputedStyle(part.element());
const colourOf = (part: Locator) => computedColour(styleOf(part).color);

test('a run’s calls are one colour, their code in the mono face, a description without the verb, a failed one red throughout; the run’s line keeps the usual colour, its count of failures alone red; an agent’s description stands before its type', async () => {
  const { steps } = turnOf([
    said('Looking.'),
    called('read', 'Read', { file_path: '/work/Example/README.md' }),
    answered('read', '# Example'),
    called('tests', 'Bash', { command: 'pnpm test', description: 'Run the backend tests' }),
    answered('tests', 'Passed.'),
    called('status', 'Bash', { command: 'git status --short\ngit log -1' }),
    answered('status', 'M a.ts'),
    called('grep', 'Grep', { pattern: 'cue', path: '/work/Example/src/chat' }),
    answered('grep', 'No such directory.', true),
    called('glob', 'Glob', { pattern: 'src/**/*.css' }),
    answered('glob', 'src/a.css'),
    said('It is in the chat.'),
    called('agent', 'Agent', { subagent_type: 'Explore', description: 'Find the cue', prompt: 'Find it.' }),
  ]);
  const screen = await mount(
    <div style={{ width: 400 }}>
      <ReplySteps steps={steps} liveFrom={null} />
    </div>,
  );
  const run = screen.getByTestId('chat.run');
  const [head, failed, tools] = [run.getByRole('button').first(), run.getByTestId('chat.run.failed'), run.getByTestId('chat.tool')];
  await expect.element(head).toHaveTextContent('Read a file, ran 2 commands, searched 2 times · 5 steps · 1 failed');
  await expect.element(failed).toHaveTextContent('1 failed');
  await expect.element(screen.getByTestId('chat.agent')).toHaveTextContent('Find the cue · Explore agent');

  await head.click();
  await expect.element(tools).toHaveLength(5);
  expect(textsOf(tools)).toEqual([
    'Read …/Example/README.md',
    'Run the backend tests',
    'Ran git status --short',
    'Searched for “cue” in …/src/chat — failed',
    'Listed src/**/*.css',
  ]);
  const mono = tools.css('.mono');
  expect(textsOf(mono)).toEqual(['…/Example/README.md', 'git status --short', '…/src/chat', 'src/**/*.css']);

  // The mouse away from the lines, so that none takes its hover's colour.
  await userEvent.unhover(head);
  const [muted, red] = ['--muted-foreground', '--destructive-text'].map((token) => computedColour(`hsl(var(${token}))`));
  expect(red).not.toEqual(muted);
  const [usual, wrong] = [tools.first(), tools.nth(3)];
  for (const line of [usual, wrong]) expect(styleOf(line.css('.mono')).fontFamily).toMatch(/monospace/);
  for (const part of [usual.getByRole('button'), usual.css('.mono'), head]) expect(colourOf(part)).toEqual(muted);
  for (const part of [wrong.getByRole('button'), wrong.css('.mono'), failed]) expect(colourOf(part)).toEqual(red);
});
