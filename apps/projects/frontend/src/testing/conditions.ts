/** What holds all work, as the gold bar is given it (use-conditions.ts), invented, each test's own fields over it. */

import type { Condition } from '@/hooks/use-conditions';

/** A condition that began at noon in Amsterdam on 20 October 2026, no halt unless its fields make it one. */
const condition = (over: Partial<Condition>): Condition => ({
  code: 'outage',
  since: '2026-10-20T10:00:00Z',
  setting: null,
  share: null,
  stale: null,
  taken_at: null,
  offer: null,
  target: null,
  ...over,
});

const halt = (over: Partial<Condition>) =>
  condition({ setting: 'cooperative_stop', stale: false, taken_at: '2026-10-20T10:00:00Z', ...over });

/** The afternoon of the day the conditions began, on which their time is the clock alone. */
export const THAT_AFTERNOON = '2026-10-20T14:00:00Z';

/** The controller unreachable. */
export const OUTAGE = condition({ code: 'outage' });

/** The week's halt at the first limit, which offers the allowance up to 97 %. */
export const weekHalt = (over: Partial<Condition> = {}) => halt({ code: 'week_halt', share: 0.92, offer: 'allowance', target: 0.97, ...over });

/** The five-hour halt, which offers nothing. */
export const FIVE_HOUR_HALT = halt({ code: 'five_hour_halt', share: 0.8 });
