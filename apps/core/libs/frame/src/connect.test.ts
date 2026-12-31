/**
 * A frame's connection, over Penpal on the two ports of a channel. At the other end are functions of the test's
 * own, and no shell.
 */

import { connect, PortMessenger } from 'penpal';
import { expect, test, vi, type TestContext } from 'vitest';
import { advance, stopClock } from 'pilot-ui/testing/clock';
import { place } from '../tests/place';
import { connectOver } from './connect';
import { VERSION, type ChannelEvent, type FrameWords, type Move, type ShellWords } from './words';

/** A frame that connects to the functions of `answers`. */
function connected({ onTestFinished }: TestContext, answers: Partial<ShellWords>) {
  const { port1, port2 } = new MessageChannel();
  const other = connect<FrameWords>({ messenger: new PortMessenger({ port: port1 }), methods: answers });
  onTestFinished(() => other.destroy());
  return { frame: connectOver(new PortMessenger({ port: port2 }), '/harbour'), other: other.promise };
}

test('A frame says its version as it connects, and begins at the place of the answer', async (context) => {
  const answer = vi.fn(() => ({ place: place({ arrival: 'reloaded' }), loadedAt: 7, shown: true, stream: true }));

  const { history, arrival, loadedAt, shown } = await connected(context, { connect: answer }).frame;

  expect(answer.mock.calls).toEqual([[VERSION]]);
  expect(history.location.href).toBe('/harbour/ships');
  expect(arrival()).toBe('reloaded');
  expect(loadedAt).toBe(7);
  expect(shown.read()).toBe(true);
});

test('A frame begins at the newest place, where the shell moved on while it answered', async (context) => {
  const { frame, other } = connected(context, {
    // The answer is made first and comes last.
    connect: async () => {
      await (await other).goTo(place({ move: 5, href: '/harbour/ships/9', key: 'nine', index: 8, arrival: 'moved' }));
      return { place: place(), loadedAt: 7, shown: true, stream: true };
    },
  });

  const { history, arrival } = await frame;

  expect(history.location.href).toBe('/harbour/ships/9');
  expect(arrival()).toBe('moved');
});

test('A frame hears that it is hidden and shown, and that it was hidden while the shell answered', async (context) => {
  const { frame, other } = connected(context, {
    connect: async () => {
      await (await other).show(false);
      return { place: place(), loadedAt: 7, shown: true, stream: true };
    },
  });
  const { shown } = await frame;
  expect(shown.read()).toBe(false);

  const heard: boolean[] = [];
  shown.onChange(() => heard.push(shown.read()));
  await (await other).show(true);
  await (await other).show(false);
  expect(heard).toEqual([true, false]);
});

test('Moves arrive in the order they were made, and a note of 200 kB goes over whole and comes back whole', async (context) => {
  const log = Array.from({ length: 5_000 }, (_, line) => `Line ${line} of the log, invented — ünïcode too`);
  const moves: Move[] = [];
  const { frame, other } = connected(context, {
    connect: () => ({ place: place(), loadedAt: 7, shown: true, stream: true }),
    move: (move) => void moves.push(move),
  });
  const { history } = await frame;

  history.replace('/harbour', {});
  history.push('/harbour/ships/7', { log });
  history.push('/harbour/ships/9', {});

  await expect.poll(() => moves.map(({ href }) => href)).toEqual(['/harbour', '/harbour/ships/7', '/harbour/ships/9']);
  const { href, note, key } = moves[1];
  expect(JSON.stringify(note).length).toBeGreaterThan(200_000);
  expect(note).toEqual({ log });

  await (await other).goTo({ move: 5, href, note, key, index: 8, arrival: 'returned' });

  expect(history.location.state).toEqual({ log, key, __TSR_key: key, __TSR_index: 8 });
});

test('The app says where a press on an entry of its own leads, for as long as it wants to, and before that nothing', async (context) => {
  const { frame, other } = connected(context, { connect: () => ({ place: place(), loadedAt: 7, shown: true, stream: true }) });
  const { onEntry } = await frame;
  const { wayTo } = await other;
  expect(await wayTo('/harbour/ships')).toBeUndefined();

  const list = { href: '/harbour/ships', note: { overHome: true }, adds: true };
  const stop = onEntry((entry) => (entry === '/harbour' ? 'back' : list));
  expect([await wayTo('/harbour/ships'), await wayTo('/harbour')]).toEqual([list, 'back']);

  stop();
  expect(await wayTo('/harbour')).toBeUndefined();
});

test('A frame hears that the stream broke and is back, and that it broke while the shell answered', async (context) => {
  const { frame, other } = connected(context, {
    connect: async () => {
      await (await other).stream(false);
      return { place: place(), loadedAt: 7, shown: true, stream: true };
    },
  });
  const { stream } = await frame;
  expect(stream.read()).toBe(false);

  const heard: boolean[] = [];
  stream.onChange(() => heard.push(stream.read()));
  await (await other).stream(true);
  await (await other).stream(false);
  expect(heard).toEqual([true, false]);
});

test('A frame asks the shell for a channel, is ready once that answers, and hears its events until it stops', async (context) => {
  const said: string[] = [];
  let have!: () => void;
  const { frame, other } = connected(context, {
    connect: () => ({ place: place(), loadedAt: 7, shown: true, stream: true }),
    listen: (channel) => {
      said.push(`listen ${channel}`);
      return new Promise((resolve) => (have = resolve));
    },
    unlisten: (channel) => void said.push(`unlisten ${channel}`),
  });
  const { listen } = await frame;
  const events: ChannelEvent[] = [];
  const ready = vi.fn();
  const { ready: there, stop } = listen('harbour/log', (event) => events.push(event));
  void there.then(ready);
  await expect.poll(() => said).toEqual(['listen harbour/log']);

  // One that comes before the answer is heard too.
  const { hear } = await other;
  await hear({ channel: 'harbour/log', name: 'log_grew', data: { up_to: 1 } });
  expect(events).toEqual([{ channel: 'harbour/log', name: 'log_grew', data: { up_to: 1 } }]);
  expect(ready).not.toHaveBeenCalled();
  have();
  await there;

  stop();
  await expect.poll(() => said).toEqual(['listen harbour/log', 'unlisten harbour/log']);
  await hear({ channel: 'harbour/log', name: 'log_grew', data: { up_to: 2 } });
  expect(events).toHaveLength(1);
});

test('A frame tells the shell of a call that takes too long, and that none does any more', async (context) => {
  stopClock('2026-05-04T10:00:00Z', { performance: true });
  const slow = vi.fn();
  const { frame } = connected(context, { connect: () => ({ place: place(), loadedAt: 7, shown: true, stream: true }), slow });
  const { timed } = await frame;
  let answer!: () => void;
  const answered = timed(new Promise<void>((resolve) => (answer = resolve)));
  await advance(8000);
  answer();
  await answered;
  await vi.waitFor(() => expect(slow.mock.calls).toEqual([[true], [false]]));
});
