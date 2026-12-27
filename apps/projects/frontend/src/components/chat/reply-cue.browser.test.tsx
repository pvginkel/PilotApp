/**
 * The cue's Thinking (reply.tsx, `CueAt`): counted from the press of Send by the page's own clock
 * where this page sent the turn's message, whatever the server's says, and by the message's record
 * where it did not, a later block counting from the same; its dots stand from "Waiting for Pilot" on.
 * That a Send from the page is known by its press is tests/chat/chat-tab/chat-tab.spec.ts's.
 */

import { expect, test } from 'vitest';
import { PILOT } from '@/components/chat/party';
import { CueAt } from '@/components/chat/reply';
import type { Phantom } from '@/lib/chat/stream-state';
import { buildChatView } from '@/lib/chat/view';
import { atRecord, recordsOf, said, sent, type Entry } from '@/testing/chat-lines';
import { mount } from '@/testing/mount';

const MINUTE = 60_000;
const SENT = Date.parse(atRecord(1));
const THINKING: Phantom = { index: 0, block: 'thinking', text: '', deltas: [] };

/** The turn in flight on Ada's message, what came of it so far after it. */
function turnAfter(...entries: Entry[]) {
  const [item] = buildChatView('chat-1', recordsOf(sent('Which tent do we take?', 1, 'ada'), ...entries));
  if (item?.kind !== 'turn') throw new Error('A message has its turn');
  return item.turn;
}

test('counts Thinking from the press of Send by this page’s clock where this page sent the message, a later block from the press still, and by the message’s record where it did not', async () => {
  // This page's clock an hour ahead of the server's: counted from the record, a press would read an hour.
  const pressed = SENT + 60 * MINUTE;
  const [first, later] = [turnAfter(), turnAfter(said('Weighing them.'))];
  const drawn = (turn: typeof first, now: number, pressedAt?: number) => <CueAt party={PILOT} turn={turn} phantom={THINKING} now={now} pressedAt={pressedAt} />;
  const screen = await mount(drawn(first, pressed + 4_000, pressed));
  const cue = screen.getByTestId('chat.cue');
  await expect.element(cue).toHaveTextContent('Thinking · 4 s');
  await screen.rerender(drawn(later, pressed + 14_000, pressed));
  await expect.element(cue).toHaveTextContent('Thinking · 14 s');
  await screen.rerender(drawn(first, SENT + 5 * MINUTE));
  await expect.element(cue).toHaveTextContent('Thinking · 5 min');
  await screen.rerender(drawn(later, SENT + 5 * MINUTE + 5_000));
  await expect.element(cue).toHaveTextContent('Thinking · 5 min 5 s');
});

test.each([
  { cue: 'Waiting for Pilot', phantom: null },
  { cue: 'Thinking · 2 s', phantom: THINKING },
])('has its dots by “$cue”', async ({ cue, phantom }) => {
  const screen = await mount(<CueAt party={PILOT} turn={turnAfter()} phantom={phantom} now={SENT + 2_000} pressedAt={undefined} />);
  await expect.element(screen.getByTestId('chat.cue')).toHaveTextContent(cue);
  const dots = screen.getByTestId('chat.cue.dots');
  await expect.element(dots).toBeVisible();
  await expect.poll(() => dots.element().getAnimations({ subtree: true }).some((each) => each.playState === 'running')).toBe(true);
});
