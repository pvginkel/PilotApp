/**
 * A turn that waits on a command its model left in the background, as a session log draws it: the
 * cue's hourglass and how long it has waited, by the wall clock, and the call's spinner, though the
 * call has its result. When a turn waits is src/lib/chat/view.test.ts's.
 */

import { afterEach, expect, test, vi } from 'vitest';
import { PILOT } from '@/components/chat/party';
import { ReplyBody, ReplyCue } from '@/components/chat/reply';
import type { ClaudeLine } from '@/lib/chat/claude-lines';
import { answered, atRecord, called, said, turnOf } from '@/testing/chat-lines';
import { advance } from '@/testing/clock';
import { mount } from '@/testing/mount';

const TASK = { task_id: 't0example1', tool_use_id: 'toolu_import' };
const LEFT: ClaudeLine[] = [
  called('toolu_import', 'Bash', { command: 'scripts/import.sh', description: 'Wait for the nightly import', run_in_background: true }),
  { type: 'system', subtype: 'task_started', ...TASK, description: 'Wait for the nightly import', is_backgrounded: true, task_type: 'local_bash' },
  answered('toolu_import', 'Command running in background with ID: t0example1.'),
  said('The import is under way.'),
  { type: 'result', subtype: 'success', is_error: false, result: 'The import is under way.' },
];

const log = (lines: ClaudeLine[]) => {
  const turn = turnOf(lines);
  return (
    <>
      <ReplyBody turn={turn} phantom={null} liveFrom={null} />
      <ReplyCue sessionId="session-waits" party={PILOT} turn={turn} phantom={null} />
    </>
  );
};

afterEach(() => {
  vi.useRealTimers();
});

test('the cue has the hourglass and counts the wait from the model’s turn’s end, and the call spins till the command’s notification', async () => {
  // 65 minutes after the model's own result line, less the second a running call waits for its spinner.
  const ended = Date.parse(atRecord(LEFT.length));
  vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout', 'setInterval', 'clearInterval', 'Date'], now: ended + 65 * 60_000 - 1_000 });
  const screen = await mount(log(LEFT));
  await advance(1_000);

  const cue = screen.getByTestId('chat.cue');
  await expect.element(cue).toHaveTextContent('Waiting on a background command · Wait for the nightly import · 65 min');
  expect(cue.element().querySelector('svg')!.classList).toContain('lucide-hourglass');
  expect(screen.getByTestId('chat.reply').element().querySelectorAll('.animate-spin')).toHaveLength(1);

  await screen.rerender(log([...LEFT, { type: 'system', subtype: 'task_notification', ...TASK, status: 'completed' }]));
  await expect.element(cue).toHaveTextContent('Working');
  expect(screen.getByTestId('chat.reply').element().querySelectorAll('.animate-spin')).toHaveLength(0);
});
