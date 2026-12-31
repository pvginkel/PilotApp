/** Which channels a stream's address names, and what Core is asked for behind that (channels.ts). */

import { expect, test } from 'vitest';
import { addressOf, StreamChannels } from '@/lib/stream/channels';

const wanted = (...channels: string[]) => new Set(channels);

test('the address names each channel, escaped where it has to be', () => {
  expect(addressOf('abc', ['harbour/log', 'harbour/søndag & co'])).toEqual({
    address: '/api/core/ui/sse/stream?request_id=abc&channel=harbour%2Flog&channel=harbour%2Fs%C3%B8ndag+%26+co',
    named: ['harbour/log', 'harbour/søndag & co'],
  });
  expect(addressOf('abc', [])).toEqual({ address: '/api/core/ui/sse/stream?request_id=abc', named: [] });
});

test('it names as many as a page server takes in a request’s line of 8 kB, and the rest are to be added', () => {
  const many = Array.from({ length: 400 }, (_, berth) => `harbour/berth-${berth}-ünïcode/log`);
  const { address, named } = addressOf('abc', many);
  expect(address.length).toBeLessThan(8000);
  expect(named.length).toBeGreaterThan(100);
  expect(named).toEqual(many.slice(0, named.length));

  const channels = new StreamChannels(named);
  expect(channels.hasAll(many)).toBe(false);
  expect(channels.changeTo(wanted(...many))).toEqual({ add: many.slice(named.length), drop: [] });
});

test('what is wanted and not there is added, what is there and not wanted dropped, and then nothing is left to ask', () => {
  const channels = new StreamChannels(['log', 'tide']);
  expect(channels.hasAll(['log', 'tide'])).toBe(true);
  expect(channels.changeTo(wanted('log', 'tide'))).toBeNull();

  const change = channels.changeTo(wanted('tide', 'weather'))!;
  expect(change).toEqual({ add: ['weather'], drop: ['log'] });
  expect(channels.hasAll(['weather'])).toBe(false);
  expect(channels.hasAll(['tide'])).toBe(true);

  channels.made(change);
  expect(channels.hasAll(['tide', 'weather'])).toBe(true);
  expect(channels.changeTo(wanted('tide', 'weather'))).toBeNull();
});

test('one that is wanted again while it is being dropped is there only once it was added anew', () => {
  const channels = new StreamChannels(['log']);
  const drop = channels.changeTo(wanted())!;
  expect(channels.hasAll(['log'])).toBe(false);

  channels.made(drop);
  const add = channels.changeTo(wanted('log'));
  expect(add).toEqual({ add: ['log'], drop: [] });
  expect(channels.hasAll(['log'])).toBe(false);
  channels.made(add!);
  expect(channels.hasAll(['log'])).toBe(true);
});

test('a change whose answer never came is asked for again, by what is wanted then', () => {
  const channels = new StreamChannels(['log', 'tide']);
  expect(channels.changeTo(wanted('log', 'weather'))).toEqual({ add: ['weather'], drop: ['tide'] });
  // Core may have made it or not: the tide is added in case, and the weather dropped.
  expect(channels.changeTo(wanted('log', 'tide'))).toEqual({ add: ['tide'], drop: ['weather'] });
  expect(channels.changeTo(wanted('log', 'tide'))).toEqual({ add: ['tide'], drop: ['weather'] });
});
