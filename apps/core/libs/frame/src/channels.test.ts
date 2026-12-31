/** The channels that a page listens to (channels.ts): when each is asked for and taken off, and who hears its events. */

import { expect, test, vi } from 'vitest';
import { channelsBy } from './channels';
import type { ChannelEvent } from './words';

const LOG = 'harbour/log';
const TIDE = 'harbour/tide';

const event = (channel: string, data: unknown = null): ChannelEvent => ({ channel, name: 'happened', data });

/** A page's channels, where the test says when each that is asked for is there. */
function channels() {
  const said: string[] = [];
  const have: (() => void)[] = [];
  const add = (channel: string) => {
    said.push(`add ${channel}`);
    return new Promise<void>((resolve) => have.push(resolve));
  };
  return { ...channelsBy(add, (channel) => said.push(`drop ${channel}`)), said, have };
}

test('A channel that two parts want is asked for once, and taken off as the last of them stops', () => {
  const { listen, said } = channels();
  const parts = [listen(LOG, vi.fn()), listen(LOG, vi.fn())];
  expect(said).toEqual([`add ${LOG}`]);

  parts[0].stop();
  parts[0].stop();
  expect(said).toEqual([`add ${LOG}`]);
  parts[1].stop();
  expect(said).toEqual([`add ${LOG}`, `drop ${LOG}`]);

  listen(LOG, vi.fn());
  expect(said).toEqual([`add ${LOG}`, `drop ${LOG}`, `add ${LOG}`]);
});

test('Each part hears that it is ready once the channel is there, one that came later too', async () => {
  const { listen, have } = channels();
  const ready: string[] = [];
  void listen(LOG, vi.fn()).ready.then(() => ready.push('the first'));
  void listen(LOG, vi.fn()).ready.then(() => ready.push('the second'));
  void listen(TIDE, vi.fn()).ready.then(() => ready.push('the tide'));
  await Promise.resolve();
  expect(ready).toEqual([]);

  have[0]();
  await vi.waitFor(() => expect(ready).toEqual(['the first', 'the second']));
  await listen(LOG, vi.fn()).ready;
  expect(ready).toEqual(['the first', 'the second']);
});

test('An event goes to each part that listens to its channel, one that listens twice twice, and to no other', async () => {
  const { listen, hear } = channels();
  const log = vi.fn();
  const tide = vi.fn();
  const twice = [listen(LOG, log), listen(LOG, log)];
  listen(TIDE, tide);

  hear(event(LOG, 1));
  hear(event('harbour/weather'));
  await Promise.resolve();
  expect(log.mock.calls).toEqual([[event(LOG, 1)], [event(LOG, 1)]]);
  expect(tide).not.toHaveBeenCalled();

  twice[0].stop();
  hear(event(LOG, 2));
  await Promise.resolve();
  expect(log).toHaveBeenCalledTimes(3);

  // One that is on its way as the part stops is heard no longer.
  hear(event(LOG, 3));
  twice[1].stop();
  await Promise.resolve();
  expect(log).toHaveBeenCalledTimes(3);
});
