/** A view of records that grow, by what it reads and what it hears (`live-view.ts`): that none is missed and none stands twice. */

import { expect, test } from 'vitest';
import { feedOf, sessionOf } from '@/lib/channel-names';
import { LiveView, type LastRead } from '@/lib/chat/live-view';
import type { ChatFrame, ChatRecord } from '@/lib/chat/records';
import type { Following } from '@/lib/following';

const RUN = 'run-1';

const record = (seq: number) => ({ seq }) as ChatRecord;
const wrote = (seq: number) => ({ session: RUN, frame: 'record', data: record(seq) });
const streamed = (text: string) => ({ session: RUN, frame: 'partial', data: text });

const said = (frame: ChatFrame): string => (frame.type === 'record' ? `record ${frame.record.seq}` : frame.type === 'partial' ? `text ${String(frame.line)}` : frame.type);

/** Lets what has settled be acted on. */
const settled = () => new Promise((resolve) => setTimeout(resolve, 0));

/** A view of one run, in order what it gave; each read waits for the test, which says up to which record it gives. */
function viewed() {
  const channels = new Map<string, Following>();
  const ended: string[] = [];
  const reads: { upTo: (seq: number) => Promise<unknown>; fail: () => Promise<unknown> }[] = [];
  const given: string[] = [];
  let last = 0;
  const give = (frame: ChatFrame) => {
    if (frame.type === 'record') {
      if (frame.record.seq <= last) return;
      last = frame.record.seq;
    }
    given.push(said(frame));
  };
  const view = new LiveView({
    follow: ([channel], following) => {
      channels.set(channel!, following);
      return () => void ended.push(channel!);
    },
    read: () =>
      new Promise<LastRead>((resolve, reject) =>
        reads.push({
          upTo: (seq) => {
            for (let next = last + 1; next <= seq; next += 1) give({ type: 'record', record: record(next) });
            resolve(new Map([[RUN, seq]]));
            return settled();
          },
          fail: () => {
            reject(new Error('The server is away'));
            return settled();
          },
        }),
      ),
    give: (_run, frame) => give(frame),
    onLive: (live) => void given.push(live ? 'live' : 'not live'),
    onDrop: () => void given.push('dropped'),
  });
  view.hearRun(RUN);
  view.readOn();
  const own = channels.get(sessionOf(RUN))!;
  return { view, channels, ended, reads, given, own, hear: (frame: unknown) => own.hears.session!(frame) };
}

/** A view that is live, its records so far up to 2. */
async function live() {
  const it = viewed();
  await it.reads[0]!.upTo(2);
  it.own.live(false);
  await it.reads[1]!.upTo(2);
  it.given.length = 0;
  return it;
}

test('It reads at once, and again once it hears the run: what was written between the two is given before what it heard', async () => {
  const { reads, given, own, hear } = viewed();
  expect(reads).toHaveLength(1);
  await reads[0]!.upTo(2);
  expect(given).toEqual(['record 1', 'record 2']);

  // Core has the channel, and the word of it is still on its way. The third record was written before that.
  hear(wrote(4));
  expect(given).toEqual(['record 1', 'record 2']);
  own.live(false);
  await reads[1]!.upTo(4);
  expect(given).toEqual(['record 1', 'record 2', 'record 3', 'record 4', 'live']);

  hear(wrote(5));
  expect(given.at(-1)).toBe('record 5');
});

test('Heard before the first read is there, it reads once more after that, and is live only then', async () => {
  const { reads, given, own } = viewed();
  own.live(false);
  expect(reads).toHaveLength(1);
  await reads[0]!.upTo(1);
  expect(given).toEqual(['record 1']);
  expect(reads).toHaveLength(2);
  await reads[1]!.upTo(1);
  expect(given).toEqual(['record 1', 'live']);
});

test('Text that came before a record that the read gave is stale, and what came behind it is given', async () => {
  const { view, reads, given, hear } = await live();
  view.readOn();
  hear(streamed('The lake'));
  hear(wrote(3));
  hear(streamed('The tent'));
  await reads[2]!.upTo(3);
  expect(given).toEqual(['record 3', 'text The tent', 'live']);
});

test('A record that comes as its number alone is read, and what comes behind it waits for that', async () => {
  const { reads, given, hear } = await live();
  hear(streamed('Before'));
  hear({ session: RUN, frame: 'too_large', data: { seq: 3 } });
  hear(streamed('Behind'));
  hear(wrote(4));
  expect(given).toEqual(['text Before']);
  await reads[2]!.upTo(3);
  expect(given).toEqual(['text Before', 'record 3', 'text Behind', 'record 4', 'live']);
});

test('One that comes so during a read has its text before it dropped, and another read after that', async () => {
  const { view, reads, given, hear } = await live();
  view.readOn();
  hear(streamed('Of the third'));
  hear({ session: RUN, frame: 'too_large', data: { seq: 3 } });
  await reads[2]!.upTo(2);
  expect(given).toEqual([]);
  await reads[3]!.upTo(3);
  expect(given).toEqual(['record 3', 'live']);
});

test('A break ends the live text, and its end has the view read on from its last record', async () => {
  const { reads, given, own, hear } = await live();
  own.lost!();
  expect(given).toEqual(['not live']);
  // Of a message whose start was lost with the break.
  hear(wrote(5));
  own.live(true);
  await reads[2]!.upTo(5);
  expect(given).toEqual(['not live', 'record 3', 'record 4', 'record 5', 'live']);
});

test('Another run that it begins to hear is waited for before anything more is given', async () => {
  const { view, channels, reads, given, hear } = await live();
  view.hearRun('run-2');
  view.readOn();
  await reads[2]!.upTo(2);
  hear(wrote(3));
  expect(given).toEqual([]);
  channels.get(sessionOf('run-2'))!.live(false);
  await reads[3]!.upTo(2);
  expect(given).toEqual(['record 3', 'live']);
});

test('A read that fails drops the view, which hears and reads nothing more', async () => {
  const { view, ended, reads, given, hear } = await live();
  view.readOn();
  await reads[2]!.fail();
  hear(wrote(3));
  view.readOn();
  expect(given).toEqual(['dropped']);
  expect(reads).toHaveLength(3);
  expect(ended).toEqual([sessionOf(RUN)]);
});

test('Closed, it stops each channel, and a read under way gives nothing more', async () => {
  const { view, ended, reads, given } = await live();
  view.hear(feedOf('lake'), {});
  view.readOn();
  view.close();
  await reads[2]!.fail();
  expect(given).toEqual([]);
  expect(ended).toEqual([sessionOf(RUN), feedOf('lake')]);
});
