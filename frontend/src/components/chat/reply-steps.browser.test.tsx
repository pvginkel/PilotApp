/**
 * A reply's step lines (reply-steps.tsx, step-line.tsx), the chat's and the session log's alike. A
 * call's line is one colour, the muted words', a failed one's the destructive words' throughout,
 * its code in the mono face. A run of calls is one line in a rounded box under the mouse and in
 * none away from it, the line where it stood; opened, the box stays, round the line and its calls,
 * a divider under the line, as an agent's open card. Each text the line shows stands for a moment,
 * one that came and went within that moment never shown, and it moves on however fast its calls
 * come, its count of failures at once (C1). A call's spinner shows once the call has run a second,
 * and goes at once. A line's icon stands on the middle of its words' capitals, the cue's under the
 * step lines', and a line is as high with code in its words as without.
 */

import { afterEach, describe, expect, test, vi } from 'vitest';
import { userEvent, type Locator } from 'vitest/browser';
import { ReplySteps } from '@/components/chat/reply-steps';
import { WorkingCue } from '@/components/chat/working-cue';
import type { ClaudeLine } from '@/lib/chat/claude-lines';
import { boxOf, textsOf } from '@/testing/boxes';
import { answered, called, said, turnOf } from '@/testing/chat';
import { advance } from '@/testing/clock';
import { computedColour } from '@/testing/colours';
import { mount } from '@/testing/mount';

/** How long a run's line holds a text it shows (`useHeld`'s `HOLD_MS`). */
const HOLD = 200;

/** How long a call runs before its line shows a spinner (`StepLine`'s `SPINNER_AFTER_MS`). */
const SPINNER_AFTER = 1000;

const NONE = 'rgba(0, 0, 0, 0)';

const steps = (lines: readonly ClaudeLine[]) => (
  <div style={{ width: 400 }}>
    <ReplySteps steps={turnOf(lines).steps} liveFrom={null} />
  </div>
);

const styleOf = (part: Locator) => getComputedStyle(part.element());

/**
 * Where a line's icon stands: `off`, its middle from the middle of the capitals of the words after
 * it, in pixels, negative above it (the capitals' middle is half a capital's height over the
 * words' baseline); `left`, its left edge on the page; `inLine`, its middle from the line's top.
 */
function iconOf(line: Locator): { off: number; left: number; inLine: number } {
  const svg = line.element().querySelector('svg')!;
  const icon = svg.getBoundingClientRect();
  const words = svg.parentElement!.nextElementSibling!;
  const probe = document.createElement('span');
  probe.style.cssText = 'display: inline-block; width: 0; height: 1cap;';
  words.prepend(probe);
  const capital = probe.getBoundingClientRect();
  probe.remove();
  const middle = (icon.top + icon.bottom) / 2;
  return { off: middle - (capital.top + capital.bottom) / 2, left: icon.left, inLine: middle - boxOf(line).top };
}

const readA = [called('read_a', 'Read', { file_path: '/work/Example/a.md' }), answered('read_a', 'A.')];
const listB = called('list_b', 'Bash', { command: 'ls', description: 'List the files' });
const agent = called('agent_e', 'Agent', { subagent_type: 'Explore', description: 'Find the cue', prompt: 'Find it.' });

test('a call’s line is one colour, its code in the mono face: the muted words’, and a failed call’s the destructive words’ throughout', async () => {
  // Each call stands between two texts, a line of its own.
  const screen = await mount(
    steps([
      said('Looking.'),
      called('read', 'Read', { file_path: '/work/Example/README.md' }),
      answered('read', '# Example'),
      said('Now the tree.'),
      called('status', 'Bash', { command: 'git status --short' }),
      answered('status', 'fatal: not a git repository', true),
      said('It is no repository.'),
    ]),
  );
  const tools = screen.getByTestId('chat.tool');
  await expect.element(tools).toHaveLength(2);
  expect(textsOf(tools)).toEqual(['Read …/Example/README.md', 'Ran git status --short — failed']);
  for (const [call, code, token] of [
    [tools.first(), '…/Example/README.md', '--muted-foreground'],
    [tools.last(), 'git status --short', '--destructive-text'],
  ] as const) {
    const colour = computedColour(`hsl(var(${token}))`);
    await expect.element(call.css('.mono')).toHaveTextContent(code);
    expect(computedColour(styleOf(call.getByRole('button')).color)).toEqual(colour);
    expect(computedColour(styleOf(call.css('.mono')).color)).toEqual(colour);
    expect(styleOf(call.css('.mono')).fontFamily).toMatch(/monospace/);
  }
});

test('a line’s icon stands on the middle of its words’ capitals, the cue’s under the step lines’ over it, and a line is as high with code in its words as without', async () => {
  const screen = await mount(
    <>
      {steps([
        called('read', 'Read', { file_path: '/work/Example/README.md' }),
        answered('read', '# Example'),
        said('And the tests.'),
        called('tests', 'Bash', { command: 'pnpm test', description: 'Run the backend tests' }),
        answered('tests', 'Passed.'),
      ])}
      <WorkingCue activity={{ kind: 'working', phase: 'Working' }} />
    </>,
  );
  const lines = screen.getByTestId('chat.tool').getByRole('button');
  await expect.element(lines).toHaveLength(2);
  expect(textsOf(lines)).toEqual(['Read …/Example/README.md', 'Run the backend tests']);
  await expect.element(lines.first().css('.mono')).toHaveLength(1);
  const cueLine = screen.getByTestId('chat.cue');

  const [code, plain, cue] = [lines.first(), lines.last(), cueLine].map((line) => ({ ...iconOf(line), height: boxOf(line).height }));
  expect(code.height).toBe(plain.height);
  for (const icon of [code, plain, cue]) expect(Math.abs(icon.off)).toBeLessThanOrEqual(0.5);
  expect(cue.left).toBe(plain.left);
  expect(cue.inLine).toBe(plain.inLine);
  expect(code.inLine).toBe(plain.inLine);
  expect(cue.height).toBe(plain.height);
});

test('a run’s line has a rounded box round it under the mouse, the line and what follows it where they stood, and none away from it; opened, the box stays away from the mouse, round the line and its calls, a divider under the line, as an agent’s open card', async () => {
  const screen = await mount(steps([...readA, listB, answered('list_b', 'a.md'), said('One file.'), agent]));
  const run = screen.getByTestId('chat.run');
  const head = run.getByRole('button').first();
  const after = screen.getByTestId('chat.text');
  const card = screen.getByTestId('chat.agent');
  await expect.element(head).toHaveTextContent('Read a file, ran a command · 2 steps');
  const boxed = (part: Locator) => ({ edge: styleOf(part).borderTopColor, ground: styleOf(part).backgroundColor });
  const place = (part: Locator) => boxOf(part).toJSON() as DOMRect;
  const drawn = boxed(card);
  expect(drawn.edge).not.toBe(NONE);

  // Away from the mouse the line has no box.
  await expect.element(run).toHaveAttribute('data-open', 'false');
  expect(boxed(run)).toEqual({ edge: NONE, ground: NONE });
  const before = { head: place(head), icon: iconOf(head), after: place(after) };

  // Under it the box is the agent's card's: its border, its ground, its corners; nothing moves.
  await head.hover();
  await expect.poll(() => boxed(run)).toEqual(drawn);
  expect(styleOf(run).borderRadius).toBe(styleOf(card).borderRadius);
  expect(place(head)).toEqual(before.head);
  expect(place(after)).toEqual(before.after);
  // The box stands round the line, 6px out on either side.
  const [box, line] = [boxOf(run), boxOf(head)];
  expect(line.left - box.left).toBeCloseTo(6, 0);
  expect(box.right - line.right).toBeCloseTo(6, 0);
  expect(line.top - box.top).toBeCloseTo(1, 0);
  expect(box.bottom - line.bottom).toBeCloseTo(1, 0);

  // Opened, the box stays away from the mouse, round the line and its calls, a divider under the line.
  await head.click();
  const tools = run.getByTestId('chat.tool');
  await expect.element(tools).toHaveLength(2);
  await userEvent.unhover(head);
  await expect.element(run).toHaveAttribute('data-open', 'true');
  expect(boxed(run)).toEqual(drawn);
  expect(place(head)).toEqual(before.head);
  expect(iconOf(head).left).toBe(before.icon.left);
  const list = run.getByTestId('chat.run.steps');
  const [opened, last, within] = [boxOf(run), boxOf(tools.last()), boxOf(list)];
  expect(opened.bottom).toBeGreaterThan(last.bottom);
  // The divider runs from one side of the box to the other, right under the line.
  expect(styleOf(list).borderTopWidth).toBe('1px');
  expect(styleOf(list).borderTopColor).toBe(drawn.edge);
  expect(within.left - opened.left).toBeCloseTo(1, 0);
  expect(within.width).toBeCloseTo(opened.width - 2, 0);
  expect(within.top).toBeCloseTo(before.head.bottom, 0);
  // The calls' icons stand under the line's.
  expect(iconOf(tools.first().getByRole('button')).left).toBe(before.icon.left);

  // Closed again, away from the mouse, the box is gone and what follows is back where it stood.
  await head.click();
  await userEvent.unhover(head);
  await expect.element(run).toHaveAttribute('data-open', 'false');
  await expect.poll(() => boxed(run)).toEqual({ edge: NONE, ground: NONE });
  expect(place(after)).toEqual(before.after);
});

describe('While its calls come', () => {
  afterEach(() => {
    vi.useRealTimers();
  });

  // Read at once: a check that waits moves the fake clock on each time it asks again.
  const reads = (part: Locator) => part.element().textContent;

  /** A run opened over its calls, the clock standing still; `next` draws the reply with more lines. */
  async function openRun(first: ClaudeLine[]) {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
    const lines = [...first];
    const screen = await mount(steps(lines));
    const run = screen.getByTestId('chat.run');
    const head = run.getByRole('button').first();
    // Its own click: the pointer's would move the fake clock on.
    (head.element() as HTMLElement).click();
    await advance(0);
    const tools = run.getByTestId('chat.tool');
    expect(tools.elements()).toHaveLength(2);
    return {
      screen,
      run,
      head,
      tools,
      next: async (...more: ClaudeLine[]) => {
        lines.push(...more);
        await screen.rerender(steps(lines));
      },
    };
  }

  test('a call’s spinner shows once the call has run a second, on its own line and its run’s, a quick call none, the next call waiting its own second; a failure shows at once', async () => {
    const { screen, head, tools, next } = await openRun([...readA, listB, answered('list_b', 'a.md')]);
    expect(reads(head)).toBe('Read a file, ran a command · 2 steps');
    const spinners = screen.css('.animate-spin');
    const last = tools.last();

    // A call that fails within its second shows its failure at once, and never a spinner.
    await next(called('grep_c', 'Grep', { pattern: 'cue' }));
    expect(reads(last)).toBe('Searching for “cue”');
    expect(last.css('svg.lucide-search').elements()).toHaveLength(1);
    expect(spinners.elements()).toHaveLength(0);
    await advance(SPINNER_AFTER - 1);
    expect(spinners.elements()).toHaveLength(0);
    await next(answered('grep_c', 'No such directory.', true));
    expect(reads(last)).toBe('Searched for “cue” — failed');
    expect(last.css('svg.lucide-circle-alert').elements()).toHaveLength(1);
    expect(spinners.elements()).toHaveLength(0);

    // The next call waits a second of its own, whatever the one before it ran.
    await next(called('read_d', 'Read', { file_path: '/work/Example/d.md' }));
    expect(reads(last)).toBe('Reading …/Example/d.md');
    await advance(SPINNER_AFTER - 1);
    expect(spinners.elements()).toHaveLength(0);
    await advance(1);
    // Its own line's, and its run's.
    expect(spinners.elements()).toHaveLength(2);
    expect(last.css('.animate-spin').elements()).toHaveLength(1);
    expect(head.css('.animate-spin').elements()).toHaveLength(1);
    expect(last.css('svg.lucide-file-text').elements()).toHaveLength(0);

    // It ends: the spinners go at once, its icon back.
    await next(answered('read_d', 'D.'));
    expect(reads(last)).toBe('Read …/Example/d.md');
    expect(spinners.elements()).toHaveLength(0);
    expect(last.css('svg.lucide-file-text').elements()).toHaveLength(1);

    // An agent's card waits its call's second the same way.
    await next(agent);
    const card = screen.getByTestId('chat.agent');
    expect(reads(card)).toBe('Find the cue · Explore agent');
    await advance(SPINNER_AFTER - 1);
    expect(card.css('.animate-spin').elements()).toHaveLength(0);
    await advance(1);
    expect(card.css('.animate-spin').elements()).toHaveLength(1);
  });

  test('a run’s line holds each text for a moment, never showing one that came and went within it, and moves on however fast its calls come; its failures show at once, and its spinner goes at once', async () => {
    const { screen, run, head, tools, next } = await openRun([...readA, listB]);
    // The run's first text shows as it forms.
    expect(reads(head)).toBe('List the files · 2 steps');

    // A failure shows at once, the words held.
    await next(answered('list_b', 'No such file.', true), called('grep_c', 'Grep', { pattern: 'cue' }));
    expect(reads(tools.last())).toBe('Searching for “cue”');
    expect(reads(run.getByTestId('chat.run.failed'))).toBe('1 failed');
    expect(reads(head)).toBe('List the files · 2 steps · 1 failed');
    // The search comes and goes within the wait, and is never shown.
    await next(answered('grep_c', 'Found.'), called('read_d', 'Read', { file_path: '/work/Example/d.md' }));
    expect(reads(tools.last())).toBe('Reading …/Example/d.md');
    expect(reads(head)).toBe('List the files · 2 steps · 1 failed');
    await advance(HOLD - 1);
    expect(reads(head)).toBe('List the files · 2 steps · 1 failed');
    await advance(1);
    expect(reads(head)).toBe('Reading …/Example/d.md · 4 steps · 1 failed');

    // A change within the wait does not start it over: the line moves on at its end.
    await next(answered('read_d', 'D.'), called('glob_e', 'Glob', { pattern: '*.css' }));
    expect(reads(tools.last())).toBe('Listing *.css');
    await advance(HOLD - 50);
    await next(answered('glob_e', 'a.css'), called('status_f', 'Bash', { command: 'git status --short' }));
    expect(reads(tools.last())).toBe('Running git status --short');
    expect(reads(head)).toBe('Reading …/Example/d.md · 4 steps · 1 failed');
    await advance(50);
    expect(reads(head)).toBe('Running git status --short · 6 steps · 1 failed');

    // The run ends: its spinner, there since its call ran a second, goes at once, its words at the wait's end.
    const spinner = head.css('.animate-spin');
    expect(spinner.elements()).toHaveLength(0);
    await advance(SPINNER_AFTER);
    expect(spinner.elements()).toHaveLength(1);
    await next(answered('status_f', 'M a.ts'), said('Two files.'));
    expect(reads(screen.getByTestId('chat.text'))).toBe('Two files.');
    expect(spinner.elements()).toHaveLength(0);
    expect(reads(head)).toBe('Running git status --short · 6 steps · 1 failed');
    await advance(HOLD);
    expect(reads(head)).toBe('Read 2 files, ran 2 commands, searched 2 times · 6 steps · 1 failed');
  });
});
