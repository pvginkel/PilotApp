/**
 * The page's end of the stream (page-stream.ts): what it asks for, when a listener is ready, and what it does as Core
 * refuses the stream or the browser is back online. At the other end is the test, which says what the page is told;
 * the two together, on the real Core, are tests/shell/stream.spec.ts's.
 */

import { advance, stopClock } from 'pilot-ui/testing/clock';
import { expect, onTestFinished, test, vi } from 'vitest';
import { PageStream, type SignedIn } from '@/lib/stream/page-stream';
import type { FromTab, ToTab } from '@/lib/stream/tabs';

/** A page's end that is open, and who is signed in, by the test's word. */
async function opened() {
  stopClock();
  const said: FromTab[] = [];
  let tell!: (said: ToTab) => void;
  let signedIn: SignedIn | Promise<SignedIn> = 'somebody';
  const reach = (given: typeof tell) => {
    tell = given;
    return { say: (each: FromTab) => void said.push(each), leave: vi.fn() };
  };
  const stream = new PageStream(reach, async () => signedIn);
  const close = stream.open();
  onTestFinished(close);
  const states: string[] = [];
  stream.state.onChange(() => states.push(stream.state.read()));
  await advance(0);
  return {
    stream,
    close,
    /** What it said since it was last asked. */
    said: () => said.splice(0),
    tell: async (word: ToTab) => {
      tell(word);
      await advance(0);
    },
    states,
    isSignedIn: (who: typeof signedIn) => void (signedIn = who),
  };
}

test('it says which channels it wants from the start, and once for all that changed in one go', async () => {
  const { stream, said } = await opened();
  expect(said()).toEqual([{ type: 'want', asked: 1, channels: [] }]);

  const log = stream.listen('log', vi.fn());
  stream.listen('tide', vi.fn());
  expect(said()).toEqual([]);
  await advance(0);
  expect(said()).toEqual([{ type: 'want', asked: 2, channels: ['log', 'tide'] }]);

  log.stop();
  stream.listen('tide', vi.fn());
  await advance(0);
  expect(said()).toEqual([{ type: 'want', asked: 3, channels: ['tide'] }]);
});

test('a listener is ready once the stream stands with its channel, and not by a word from before it asked', async () => {
  const { stream, tell } = await opened();
  const ready: string[] = [];
  void stream.listen('log', vi.fn()).ready.then(() => ready.push('log'));
  await advance(0);
  await tell({ type: 'stands', asked: 1 });
  expect(stream.state.read()).toBe('stands');
  expect(ready).toEqual([]);

  void stream.listen('tide', vi.fn()).ready.then(() => ready.push('tide'));
  await tell({ type: 'stands', asked: 2 });
  expect(ready).toEqual(['log']);
  await tell({ type: 'stands', asked: 3 });
  expect(ready).toEqual(['log', 'tide']);
});

test('an event goes to who listens to its channel', async () => {
  const { stream, tell } = await opened();
  const heard = vi.fn();
  stream.listen('log', heard);
  const event = { channel: 'log', name: 'log_grew', data: { up_to: 3 } };
  await tell({ type: 'event', event });
  await tell({ type: 'event', event: { ...event, channel: 'tide' } });
  expect(heard.mock.calls).toEqual([[event]]);
});

test('how the stream stands is told as it changes: it broke, was tried in vain, and is back', async () => {
  const { states, tell } = await opened();
  await tell({ type: 'stands', asked: 1 });
  await tell({ type: 'down', retrying: false });
  await tell({ type: 'down', retrying: true });
  await tell({ type: 'down', retrying: true });
  await tell({ type: 'stands', asked: 1 });
  expect(states).toEqual(['stands', 'connecting', 'retrying', 'stands']);
});

test('one that Core refused is opened at once for somebody who is signed in, and after a wait where it is refused again', async () => {
  const { states, tell, said } = await opened();
  await tell({ type: 'stands', asked: 1 });
  said();
  await tell({ type: 'refused' });
  expect(states).toEqual(['stands', 'connecting']);
  expect(said()).toEqual([{ type: 'open' }]);

  await tell({ type: 'refused' });
  await advance(999);
  expect(said()).toEqual([]);
  await advance(1);
  expect(said()).toEqual([{ type: 'open' }]);

  // It stood, so that the next refusal is the first again.
  await tell({ type: 'stands', asked: 1 });
  await tell({ type: 'refused' });
  expect(said()).toEqual([{ type: 'open' }]);
});

test('while nobody can say who is signed in it is tried again after each wait, and for nobody not at all', async () => {
  const { states, tell, said, isSignedIn } = await opened();
  await tell({ type: 'stands', asked: 1 });
  said();
  isSignedIn('unknown');
  for (const wait of [1000, 2000, 4000, 5000]) {
    await tell({ type: 'refused' });
    await advance(wait - 1);
    expect(said()).toEqual([]);
    await advance(1);
    expect(said()).toEqual([{ type: 'open' }]);
  }
  expect(states).toEqual(['stands', 'connecting', 'retrying']);

  isSignedIn('nobody');
  await tell({ type: 'refused' });
  await advance(60_000);
  expect(said()).toEqual([]);
});

test('one that is back before anybody can say who is signed in stays so, as where another tab had it opened', async () => {
  const { states, tell, isSignedIn } = await opened();
  await tell({ type: 'stands', asked: 1 });
  let say!: (who: SignedIn) => void;
  isSignedIn(new Promise((resolve) => (say = resolve)));
  await tell({ type: 'refused' });
  await tell({ type: 'stands', asked: 1 });
  say('unknown');
  await advance(0);
  expect(states).toEqual(['stands', 'connecting', 'stands']);
});

test('back online it says so, for as long as it is open, and hears nothing behind that', async () => {
  const { stream, tell, said, close } = await opened();
  said();
  window.dispatchEvent(new Event('online'));
  expect(said()).toEqual([{ type: 'open' }]);

  await tell({ type: 'stands', asked: 1 });
  close();
  expect(stream.state.read()).toBe('connecting');
  window.dispatchEvent(new Event('online'));
  await tell({ type: 'stands', asked: 1 });
  expect(said()).toEqual([]);
  expect(stream.state.read()).toBe('connecting');
});
