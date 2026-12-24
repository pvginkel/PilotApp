/**
 * A reply as it is drawn (reply.tsx): its texts and its calls stand at once where motion is reduced,
 * their fades and the chevron's turn instant, while the cue's dots and a running call's spinner
 * move, and fade and turn where it is not (D2); a heading that opens a text after its steps keeps
 * its space above, the reply's first text starting flush (A7); and its cue counts Thinking from the
 * turn's first record where no person sent the turn its message.
 */

import { afterEach, expect, test, vi } from 'vitest';
import { commands, type Locator } from 'vitest/browser';
import { PILOT } from '@/components/chat/party';
import { ReplyBody, ReplyCue } from '@/components/chat/reply';
import { WorkingCue } from '@/components/chat/working-cue';
import type { Phantom } from '@/lib/chat/stream-state';
import { answered, called, said, STARTED, turnOf } from '@/testing/chat';
import { advance } from '@/testing/clock';
import { mount } from '@/testing/mount';

const read = called('read', 'Read', { file_path: '/work/Example/README.md' });
const phantom = (over: Partial<Phantom> = {}): Phantom => ({ index: 0, block: 'text', text: '', deltas: [], ...over });

const styleOf = (part: Locator) => getComputedStyle(part.element());

/** Whether anything in the element, its pseudo-elements included, runs an animation, a style's or a script's. */
const moving = (part: Locator) => part.element().getAnimations({ subtree: true }).some((animation) => animation.playState === 'running');

test('stands at once under reduced motion, its fades and its chevron’s turn instant, while the cue’s dots and a running call’s spinner move; under no preference they fade and turn', async () => {
  // Live from its first record, so that each fades in.
  const cue = <WorkingCue activity={{ kind: 'tool', phase: 'Working' }} />;
  const screen = await mount(
    <>
      <ReplyBody turn={turnOf([said('Looking.'), read])} phantom={null} liveFrom={1} />
      {cue}
    </>,
  );
  const spinner = screen.css('.animate-spin');
  const dots = screen.getByTestId('chat.cue.dots');
  const chevron = screen.getByTestId('chat.tool').css('svg.lucide-chevron-right');
  await expect.element(spinner).toBeVisible();
  /** Each fade's duration and where its opacity stands. */
  const fades = () => screen.css('.animate-fade-in').elements().map((element) => [getComputedStyle(element).animationDuration, getComputedStyle(element).opacity]);

  // The text and the call: each on its last frame from the start, shown whole.
  expect(fades()).toEqual([
    ['0s', '1'],
    ['0s', '1'],
  ]);
  expect(styleOf(chevron).transitionDuration).toBe('0s');
  expect(styleOf(spinner).animationDuration).toBe('1s');
  expect(moving(spinner)).toBe(true);
  await expect.poll(() => moving(dots)).toBe(true);

  await commands.emulateMedia({ reducedMotion: 'no-preference' });
  // A fade the switch finds under way runs on to its end.
  await expect.poll(fades).toEqual([
    ['0.2s', '1'],
    ['0.2s', '1'],
  ]);
  expect(styleOf(chevron).transitionDuration).toBe('0.15s');
  expect(moving(spinner)).toBe(true);
  await expect.poll(() => moving(dots)).toBe(true);

  // A streamed text's latest delta stays fresh until the next comes.
  await screen.rerender(
    <>
      <ReplyBody turn={turnOf([said('Looking.'), read, answered('read', '# Example')])} phantom={phantom({ text: 'The tent ', deltas: [{ at: 0, t: performance.now() }] })} liveFrom={1} />
      {cue}
    </>,
  );
  await expect.element(screen.getByTestId('chat.phantom')).toHaveTextContent('The tent');
  const fresh = screen.getByTestId('chat.phantom').css('.delta-fresh');
  expect(styleOf(fresh).animationDuration).toBe('0.3s');
  await commands.emulateMedia({ reducedMotion: 'reduce' });
  await expect.poll(() => styleOf(fresh).animationDuration).toBe('0s');
  expect(styleOf(fresh).opacity).toBe('1');
});

test('a heading that opens a text after its steps keeps its space above; the reply’s first text starts flush', async () => {
  const lines = [said('## Looking\n\nIn the chat’s folder.'), read, answered('read', '# Example'), said('## Found\n\nIt is in the reply.')];
  const screen = await mount(<ReplyBody turn={turnOf(lines, { running: false })} phantom={null} liveFrom={null} />);
  await expect.element(screen.getByTestId('chat.text')).toHaveLength(2);
  /** Its size and the space it keeps above it, whether it opens its text, and how far it stands under what comes before that text, none where it is the first. */
  const headingOf = (name: string) => {
    const heading = screen.getByRole('heading', { name }).element();
    const text = heading.closest('[data-testid="chat.text"]')!;
    const before = text.previousElementSibling;
    const style = getComputedStyle(heading);
    return {
      size: parseFloat(style.fontSize),
      above: parseFloat(style.marginTop),
      opens: heading.parentElement!.firstElementChild === heading,
      gap: before && heading.getBoundingClientRect().top - before.getBoundingClientRect().bottom,
    };
  };
  expect(headingOf('Looking')).toMatchObject({ opens: true, above: 0, gap: null });
  const found = headingOf('Found');
  expect(found.opens).toBe(true);
  expect(found.above).toBeCloseTo(1.4 * found.size, 1);
  expect(found.gap).toBeGreaterThanOrEqual(found.above - 0.5);
});

afterEach(() => {
  vi.useRealTimers();
});

test('counts Thinking from its turn’s first record, where no person sent the turn its message', async () => {
  vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval', 'Date'], now: Date.parse(STARTED) + 4_000 });
  const turn = turnOf([said('Looking.'), read, answered('read', '# Example')]);
  const screen = await mount(<ReplyCue sessionId="session-1" party={PILOT} turn={turn} phantom={phantom({ block: 'thinking' })} />);
  const cue = screen.getByTestId('chat.cue');
  expect(cue.element().textContent).toBe('Thinking · 4 s');
  vi.setSystemTime(Date.parse(STARTED) + 2 * 60_000);
  document.dispatchEvent(new Event('visibilitychange'));
  await advance(0);
  expect(cue.element().textContent).toBe('Thinking · 2 min');
});
