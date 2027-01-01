/** The shell's answer to a frame that connects, and who is signed in there, invented, each test's own fields over it. */

import type { Person, Welcome } from '../src/words';
import { place } from './place';

/** Ada, on the record. */
export const person = (over: Partial<Person> = {}): Person => ({
  handle: 'ada',
  handle_prefill: null,
  name: 'Ada Example',
  initials: 'AE',
  avatar_slot: 1,
  alarms: true,
  ...over,
});

export const welcome = (over: Partial<Welcome> = {}): Welcome => ({
  place: place(),
  loadedAt: 7,
  shown: true,
  person: person(),
  look: { theme: 'light', size: null },
  stream: true,
  press: false,
  keyboard: false,
  ...over,
});
