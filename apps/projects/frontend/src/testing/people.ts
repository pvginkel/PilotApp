/** Who is signed in, invented, as the shell tells it, each test's own fields over it. */

import type { usePerson } from '@/hooks/use-person';

type Person = ReturnType<typeof usePerson>;

/** Ada, on the record, her alarms switch on as a new person's is. */
export const person = (over: Partial<Person> = {}): Person => ({
  handle: 'ada',
  handle_prefill: null,
  name: 'Ada Example',
  initials: 'AE',
  avatar_slot: 1,
  alarms: true,
  ...over,
});
