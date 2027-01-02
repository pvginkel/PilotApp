/**
 * How a reply ends in the chat (reply.tsx): a stopped turn as it streamed, less the block half
 * written, "· Stopped" by its time, and a failed one its reason in red and "· Failed" (F44); and the
 * copy beside the time of a reply that said something (F185.4), its texts as written, a blank line
 * apart. That a copy's links of Pilot's own are the full ones is lib/permalinks-full.browser.test.ts's;
 * a Stop on its way to the server and back is tests/chat/composer.spec.ts's.
 */

import { expect, test } from 'vitest';
import type { ChatFrame } from '@/lib/chat/records';
import { initialStreamState, streamReducer } from '@/lib/chat/stream-state';
import { boxOf, textsOf } from 'pilot-ui/testing/boxes';
import { answered, called, ended, lineIn, recordsOf, said, sent } from '@/testing/chat-lines';
import { copies } from 'pilot-ui/testing/clipboard';
import { advance, stopClock } from 'pilot-ui/testing/clock';
import { computedColour, coloursOf } from 'pilot-ui/testing/colours';
import { newToasts } from '@/testing/mount';
import { chatOf, projectChat } from '@/testing/project-chat';

test('a stopped turn stands as it streamed, its half-written block gone, “· Stopped” by its time; a failed one has its reason in red and “· Failed”', async () => {
  const [asked, first, stop] = recordsOf(sent('Survey the campsites.', 1, 'ada'), said('Three sites so far.'), ended({ interrupted: true }));
  const event = (event: object): ChatFrame => ({ type: 'partial', line: { type: 'stream_event', event } as never });
  const streamed: ChatFrame[] = [
    { type: 'record', record: asked! },
    { type: 'record', record: first! },
    event({ type: 'content_block_start', index: 0, content_block: { type: 'text', text: '' } }),
    event({ type: 'content_block_delta', index: 0, delta: { type: 'text_delta', text: 'The fourth ' } }),
  ];
  /** What the chat's stream holds once it gave `frames`. */
  const after = (frames: ChatFrame[]) => frames.reduce((state, frame) => streamReducer(state, { type: 'frame', frame, now: 0 }), initialStreamState);
  const chatAfter = (frames: ChatFrame[], answering: boolean) => {
    const stream = after(frames);
    return chatOf('survey', stream.records, { answering, stream });
  };
  const chat = await projectChat({ chats: [chatAfter(streamed, true)] });
  const [phantom, ends, failures] = ['chat.phantom', 'chat.answer.end', 'chat.failure'].map((part) => chat.screen.getByTestId(part));
  await expect.element(phantom!).toHaveTextContent('The fourth');

  const stopped: ChatFrame[] = [...streamed, { type: 'record', record: stop! }];
  expect(after(stopped).phantom).toBeNull();
  await chat.redraw({ chats: [chatAfter(stopped, false)] });
  await expect.element(phantom!).not.toBeInTheDocument();
  expect(textsOf(chat.texts)).toEqual(['Three sites so far.']);
  expect(textsOf(ends!)).toEqual(['11:00· Stopped']);
  await expect.element(failures!).not.toBeInTheDocument();

  const failed = recordsOf(sent('Survey the campsites.', 1, 'ada'), said('Three sites so far.'), ended({ interrupted: true }), sent('Carry on.', 2, 'ada'), ended({ isError: true, result: 'The model is overloaded.' }, 2));
  await chat.redraw({ chats: [chatOf('survey', failed)] });
  expect(textsOf(failures!)).toEqual(['The model is overloaded.']);
  const red = computedColour('hsl(var(--destructive-text))');
  expect(coloursOf(failures!.getByText('The model is overloaded.').element()).text).toEqual(red);
  expect(textsOf(ends!)).toEqual(['11:00· Stopped', '11:00· Failed']);
  expect(coloursOf(ends!.last().getByText('· Failed').element()).text).toEqual(red);
});

test('an ended reply has its copy beside its time, in the row’s own height: what Pilot said in it as written, its texts a blank line apart, a check showing for a moment; a running reply has none, nor one that said nothing', async () => {
  const first = 'The **dome** is lighter:\n\n- 2 kg\n- one pole';
  const second = 'Take `the dome`.';
  const answer = [
    sent('Which tent do we take?', 1, 'ada'),
    said(first),
    called('read', 'Read', { file_path: '/work/Example/tents.md' }),
    answered('read', '# Tents'),
    said(second),
  ];
  const copied = copies();
  const toasts = newToasts();
  const chat = await projectChat({ chats: [chatOf('tent', recordsOf(...answer), { answering: true })] }, { toasts });
  const [ends, copy] = ['chat.answer.end', 'chat.answer.copy'].map((part) => chat.screen.getByTestId(part));
  await expect.element(chat.texts).toHaveLength(2);
  await expect.element(copy!).not.toBeInTheDocument();

  await chat.redraw({ chats: [chatOf('tent', recordsOf(...answer, ended()))] });
  await expect.element(copy!).toHaveAttribute('title', 'Copy the reply');
  const [time, at] = [boxOf(ends!.css('time')), boxOf(copy!)];
  expect(at.left).toBeGreaterThanOrEqual(time.right);
  expect(at.top + at.height / 2).toBeCloseTo(time.top + time.height / 2, 0);

  // The check stands for 1.5 s: until the clock moves, as long as the test looks at it.
  stopClock();
  await copy!.click();
  await expect.element(copy!).toHaveAttribute('data-copy-state', 'success');
  expect(toasts.showSuccess.mock.calls).toEqual([['Reply copied', 'copy']]);
  expect(await copied.text()).toBe(`${first}\n\n${second}`);
  await advance(1_500);
  await expect.element(copy!).toHaveAttribute('data-copy-state', 'idle');

  const silent = [sent('Check the pegs.', 2, 'ada'), lineIn(2, called('pegs', 'Read', { file_path: '/work/Example/pegs.md' })), lineIn(2, answered('pegs', '# Pegs')), ended({}, 2)];
  await chat.redraw({ chats: [chatOf('tent', recordsOf(...answer, ended(), ...silent))] });
  await expect.element(ends!).toHaveLength(2);
  await expect.element(copy!).toHaveLength(1);
  expect(boxOf(ends!.first()).height).toBe(boxOf(ends!.last()).height);
});
