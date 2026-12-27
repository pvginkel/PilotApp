/** Who is signed in, invented, as the API answers it, each test's own fields over it. */

import type { Self, usePerson } from '@/hooks/use-self';

type Person = ReturnType<typeof usePerson>;

/** Ada, on the record, her two switches on as a new person's are. */
export const person = (over: Partial<Person> = {}): Person => ({
  handle: 'ada',
  handle_prefill: null,
  name: 'Ada Example',
  initials: 'AE',
  avatar_slot: 1,
  alarms: true,
  join_calls: true,
  ...over,
});

/** Ada at her first sign-in, her handle not chosen yet. */
export const newcomer = (over: Partial<Self> = {}): Self => ({
  handle: null,
  handle_prefill: 'ada',
  name: 'Ada Example',
  initials: 'AE',
  avatar_slot: null,
  alarms: null,
  join_calls: null,
  ...over,
});
