/**
 * An open work item's one line through its run (F26.2, C4, W2), as its open box draws it: the server's own
 * words while the session comes up, the call it runs alone, in the cue's one colour, its code in the
 * mono face, Thinking and Writing alone, the sub-agent it waits for and that one's description past a
 * " · ", or that the pause holds its start; its icon its state's, and nothing in it moving. On a phone
 * the description stands on a line of its own under the phase, and a call is cut once in the phase's
 * place. That the run moves it live is tests/work/timeline.spec.ts's.
 */

import { expect, test } from 'vitest';
import { page, type Locator } from 'vitest/browser';
import { Line } from '@/components/timeline/work';
import { boxOf } from 'pilot-ui/testing/boxes';
import { mount } from '@/testing/mount';
import { work } from '@/testing/timeline';

type Work = ReturnType<typeof work>;
type CurrentLine = NonNullable<Work['current_line']>;

const on = (over: Partial<CurrentLine>, session: Partial<Work> = {}) =>
  work({ current_line: { state: 'working', since: '2026-10-20T09:20:00Z', text: null, step: null, agent: null, task: null, ...over }, ...session });

const boxed = (session: Work) => (
  <article className="item open">
    <Line work={session} />
  </article>
);

async function lined(session: Work) {
  const screen = await mount(boxed(session));
  const line = screen.getByTestId('timeline.work.line');
  const cue = line.getByTestId('chat.cue');
  return {
    now: (next: Work) => screen.rerender(boxed(next)),
    line,
    cue,
    icon: cue.css('svg'),
    /** The box its icon stands in. */
    lead: cue.css(':scope > span').first(),
    code: cue.css('.mono'),
    /** The phase's words, after the cue's icon. */
    phase: cue.css(':scope > span').nth(1),
    separator: line.css('.sep'),
    detail: line.getByTestId('timeline.work.detail'),
  };
}

const colourOf = (part: Locator) => getComputedStyle(part.element()).color;
const clipped = (part: Locator) => part.element().scrollWidth > part.element().clientWidth;

/** Nothing in the line moves: no dancing dots, and no animation of any kind. */
function expectStill(line: Locator) {
  expect(line.getByTestId('chat.cue.dots').query()).toBeNull();
  expect(line.element().getAnimations({ subtree: true })).toEqual([]);
}

test('is the server’s words as it comes up, the call it runs alone, Thinking and Writing alone, the agent it waits for with its description, each under its own icon, standing still', async () => {
  const { now, line, cue, icon, code, phase, separator, detail } = await lined(on({ state: 'starting', text: 'Preparing example-1…' }, { state: 'starting', started_at: null }));

  // The power icon while the environment is prepared, and while the session is created.
  for (const [words, next] of [
    ['Preparing example-1', null],
    ['Creating the session', on({ state: 'starting', text: 'Creating the session…' })],
  ] as const) {
    if (next !== null) await now(next);
    await expect.element(line).toHaveTextContent(words);
    await expect.element(icon).toHaveClass('lucide-power');
    expect(detail.query()).toBeNull();
    expectStill(line);
  }

  // The call it runs alone, in the cue's one colour, its path in the mono face.
  await now(on({ step: { tool: 'Read', input: { file_path: '/work/Example/README.md' } } }));
  await expect.element(line).toHaveTextContent('Reading …/Example/README.md');
  await expect.element(icon).toHaveClass('lucide-wrench');
  await expect.element(code).toHaveTextContent('…/Example/README.md');
  expect(getComputedStyle(code.element()).fontFamily).toMatch(/monospace/);
  expect(colourOf(code)).toBe(colourOf(cue));
  expectStill(line);

  for (const [state, words] of [
    ['thinking', 'Thinking'],
    ['writing', 'Writing'],
  ] as const) {
    await now(on({ state }));
    await expect.element(line).toHaveTextContent(words);
    expectStill(line);
  }

  // The description past a " · ", a space's width from either side.
  await now(on({ state: 'waiting', agent: { type: 'Explore', description: 'Survey the stylesheets' } }));
  await expect.element(cue).toHaveTextContent('Waiting for the Explore agent');
  await expect.element(detail).toHaveTextContent('Survey the stylesheets');
  expect(boxOf(separator).left - boxOf(phase).right).toBeCloseTo(4, 0);
  expect(boxOf(detail).left - boxOf(separator).right).toBeCloseTo(4, 0);
  expectStill(line);
});

test('of a start the pause holds reads “Paused”, standing still', async () => {
  const { line, cue } = await lined(work({ state: 'held', held_reason: 'paused', environment: null, started_at: null }));
  await expect.element(line).toHaveAttribute('data-state', 'held');
  await expect.element(cue).toHaveTextContent('Paused');
  expectStill(line);
});

test('on a phone puts a sub-agent’s description on a line of its own under the phase, from the cue’s icon, its “ · ” gone, the phase whole; a call is cut once in the phase’s place', async () => {
  await page.viewport(390, 844);
  const description = 'List the closed lists in the reference documents of the project and of each of its slices';
  const { now, line, cue, lead, phase, separator, detail } = await lined(on({ state: 'waiting', agent: { type: 'Explore', description } }));
  await expect.element(cue).toHaveTextContent('Waiting for the Explore agent');
  await expect.element(detail).toHaveTextContent(description);
  await expect.element(separator).not.toBeVisible();

  expect(clipped(phase)).toBe(false);
  expect(clipped(detail)).toBe(true);
  const row = boxOf(cue);
  expect(boxOf(detail).top).toBeGreaterThanOrEqual(row.bottom - 1);
  const zoom = Number(getComputedStyle(document.documentElement).getPropertyValue('--zoom'));
  const textAt = boxOf(detail).left + parseFloat(getComputedStyle(detail.element()).paddingLeft) * zoom;
  expect(Math.abs(textAt - boxOf(lead).left)).toBeLessThan(1);

  // A command's description stands alone, without the verb, in the phase's place.
  await now(on({ step: { tool: 'Bash', input: { command: 'ls', description } } }));
  await expect.element(line).toHaveTextContent(description);
  expect(detail.query()).toBeNull();
  expect(clipped(phase)).toBe(true);
  expect(boxOf(line).height).toBeLessThan(row.height + 1);
});
