/**
 * What holds work, as Core has it for the gold bar: an invented harbour's fog, each test's own fields over it, and the
 * four conditions of today's app, as its backend sends them (apps/projects/backend/app/services/condition_words.py).
 */

import type { Condition } from '@/lib/conditions';

let made = 0;

/** The harbour's fog, since noon in Amsterdam on 20 October 2026, with nothing to press. */
export const condition = (over: Partial<Condition> = {}): Condition => ({
  id: ++made,
  key: 'fog',
  weight: 10,
  icon: 'hourglass',
  words: 'Fog in the harbour',
  title: 'The harbour has been in fog',
  detail: ['No ship sails.'],
  since: '2026-10-20T10:00:00Z',
  button: null,
  ...over,
});

/** What can be done about the fog. */
export const PILOTS = { words: 'Send the pilots out', does: 'Every ship gets a pilot.', address: '/api/harbour/ui/pilots/3' };

/** The afternoon of the day on which it began, when its time is the clock alone. */
export const THAT_AFTERNOON = '2026-10-20T14:00:00Z';

/** The controller unreachable. */
export const OUTAGE = condition({
  key: 'outage',
  weight: 40,
  icon: 'server-off',
  words: 'Controller unreachable',
  title: 'The controller has been unreachable',
  detail: ['Nothing starts until it answers.'],
});

/** Pilot updating its store. */
export const UPDATE = condition({
  key: 'store_update',
  weight: 30,
  icon: 'refresh-cw',
  words: 'Pilot is updating',
  title: 'Pilot is updating its store',
  detail: ['No chat answers and no job of Pilot’s starts until it is done; work items go on.'],
});

/** The week's halt at the first limit, by a reading that is old, which offers the allowance up to 97 %. */
export const WEEK_HALT = condition({
  key: 'week_halt',
  weight: 20,
  icon: 'octagon-pause',
  words: 'Halted at the week’s limit',
  title: 'Work items have been halted at the week’s usage limit',
  detail: [
    '92% of the week’s quota is used, as of ',
    { at: '2026-10-20T11:20:00Z' },
    '. No work item starts until a reading puts it under the limit; chats and Pilot’s own jobs go on.',
  ],
  button: { words: 'Go on to 97%', does: 'Work items go on until 97% of the week’s quota is used.', address: '/api/projects/ui/quota-overrules/allowance' },
});

/** The five-hour halt, which offers nothing. */
export const FIVE_HOUR_HALT = condition({
  key: 'five_hour_halt',
  icon: 'hourglass',
  words: 'Halted at the five-hour limit',
  title: 'Work items have been halted at the five-hour usage limit',
  detail: [
    '80% of the five-hour window’s quota is used. Pilot has stopped every running work item, and none starts until a reading puts it under the limit; chats and Pilot’s own jobs go on.',
  ],
});
