/** Who is signed in, invented, as Core answers it, each test's own fields over it. */

import type { Self } from '@/hooks/use-self';

/** Ada, on the record, her alarms switch on as a new person's is. */
export const person = (over: Partial<Self> = {}): Self => ({
  handle: 'ada',
  handle_prefill: null,
  name: 'Ada Example',
  initials: 'AE',
  avatar_slot: 1,
  alarms: true,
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
  ...over,
});
