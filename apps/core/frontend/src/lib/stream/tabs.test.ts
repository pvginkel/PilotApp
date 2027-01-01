/**
 * The tabs of a browser on the one stream (tabs.ts): which channels it is to have, whose an event is, and when a tab
 * hears that it stands. The stream here is the test's own, which says how it is: what Core's does is
 * tests/shell/stream.spec.ts's.
 */

import type { ChannelEvent } from 'pilot-core-frame';
import { expect, test } from 'vitest';
import { Tabs, type ToTab } from '@/lib/stream/tabs';

const event = (channel: string): ChannelEvent => ({ channel, name: 'happened', data: null });

function tabs() {
  const did: string[] = [];
  /** How the stream is, which the test changes. */
  const stream = {
    stands: false,
    retrying: false,
    idle: true,
    had: new Set<string>(),
    has: (channels: Iterable<string>) => [...channels].every((channel) => stream.had.has(channel)),
    want: (channels: ReadonlySet<string>) => did.push(`want ${[...channels].join(' ')}`.trim()),
    open: () => {
      did.push('open');
      stream.idle = false;
    },
    close: () => did.push('close'),
  };
  let watcher!: ConstructorParameters<typeof Tabs>[0] extends (watcher: infer Watcher) => unknown ? Watcher : never;
  const all = new Tabs((given) => {
    watcher = given;
    return stream;
  });
  const join = () => {
    const told: ToTab[] = [];
    const { hear, leave } = all.join((said) => told.push(said));
    let asked = 0;
    return {
      want: (...channels: string[]) => hear({ type: 'want', asked: ++asked, channels }),
      open: () => hear({ type: 'open' }),
      leave,
      /** What it was told since it was last asked. */
      told: () => told.splice(0),
    };
  };
  const is = (how: Partial<Pick<typeof stream, 'stands' | 'retrying' | 'idle'>>, ...had: string[]) => {
    Object.assign(stream, how, { had: new Set(had) });
    watcher.changed();
  };
  return { join, is, did: () => did.splice(0), heard: (each: ChannelEvent) => watcher.heard(each), refused: () => watcher.refused(), stream };
}

test('the first tab has the stream opened, which has what all want together, and the last to leave has it closed', () => {
  const { join, did } = tabs();
  const [one, other] = [join(), join()];
  expect(did()).toEqual([]);
  one.want('log', 'tide');
  expect(did()).toEqual(['want log tide', 'open']);
  other.want('tide', 'weather');
  expect(did()).toEqual(['want log tide weather']);

  one.want('tide');
  expect(did()).toEqual(['want tide weather']);
  one.leave();
  expect(did()).toEqual(['want tide weather']);
  other.leave();
  expect(did()).toEqual(['want', 'close']);
});

test('an event goes to each tab that wants its channel, and where none does to nobody', () => {
  const { join, heard } = tabs();
  const [one, other] = [join(), join()];
  one.want('log', 'tide');
  other.want('tide');
  one.told();
  other.told();

  for (const channel of ['log', 'tide', 'weather']) heard(event(channel));
  expect(one.told()).toEqual([
    { type: 'event', event: event('log') },
    { type: 'event', event: event('tide') },
  ]);
  expect(other.told()).toEqual([{ type: 'event', event: event('tide') }]);
});

test('a tab hears that the stream stands once that has every channel it wanted last, whatever another waits for', () => {
  const { join, is } = tabs();
  const [one, other] = [join(), join()];
  one.want('log');
  other.want('tide');
  expect(one.told()).toEqual([{ type: 'down', retrying: false }]);

  is({ stands: true }, 'log');
  expect(one.told()).toEqual([{ type: 'stands', asked: 1 }]);
  expect(other.told()).toEqual([{ type: 'down', retrying: false }]);
  is({ stands: true }, 'log', 'tide');
  expect(one.told()).toEqual([]);
  expect(other.told()).toEqual([{ type: 'stands', asked: 1 }]);

  // One that wants more is told again, and the stream did not go meanwhile.
  one.want('log', 'weather');
  expect(one.told()).toEqual([]);
  is({ stands: true }, 'log', 'tide', 'weather');
  expect(one.told()).toEqual([{ type: 'stands', asked: 2 }]);
  // What another has already is there at once.
  other.want('weather');
  expect(other.told()).toEqual([{ type: 'stands', asked: 2 }]);
});

test('every tab hears that it broke, and that it is back, one that joins meanwhile how it is', () => {
  const { join, is } = tabs();
  const one = join();
  one.want('log');
  is({ stands: true }, 'log');
  one.told();

  is({ stands: false });
  is({ stands: false, retrying: true });
  expect(one.told()).toEqual([
    { type: 'down', retrying: false },
    { type: 'down', retrying: true },
  ]);
  const late = join();
  late.want('log');
  expect(late.told()).toEqual([{ type: 'down', retrying: true }]);

  is({ stands: true, retrying: false }, 'log');
  expect(one.told()).toEqual([{ type: 'stands', asked: 1 }]);
  expect(late.told()).toEqual([{ type: 'stands', asked: 1 }]);
});

test('a refusal is every tab’s to hear, and it is opened again by one that says so, or that is new', () => {
  const { join, refused, did, stream } = tabs();
  const [one, other] = [join(), join()];
  one.want();
  other.want();
  one.told();
  other.told();
  did();

  stream.idle = true;
  refused();
  expect([one.told(), other.told()]).toEqual([[{ type: 'refused' }], [{ type: 'refused' }]]);
  expect(did()).toEqual([]);
  one.open();
  expect(did()).toEqual(['open']);

  stream.idle = true;
  refused();
  join().want();
  expect(did()).toEqual(['want', 'open']);
});

test('every tab hears that it stands again after Core refused it while it stood', () => {
  const { join, is, refused, stream } = tabs();
  const [one, other] = [join(), join()];
  one.want('log');
  other.want('tide');
  is({ stands: true, idle: false }, 'log', 'tide');
  one.told();
  other.told();

  Object.assign(stream, { stands: false, idle: true });
  refused();
  one.open();
  is({ stands: true }, 'log', 'tide');
  const both: ToTab[] = [{ type: 'refused' }, { type: 'stands', asked: 1 }];
  expect([one.told(), other.told()]).toEqual([both, both]);
});
