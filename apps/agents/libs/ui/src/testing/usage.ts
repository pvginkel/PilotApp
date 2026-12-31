/** The week's usage, invented, for the tests of the ring and for those of a page that has it. */

import type { Usage } from '../usage';

/** One of the plan's limits, the week's unless its fields make it another: 62 %, reset on Friday 23 October 2026 at 10:00 in Amsterdam. */
export const usageLimit = (over: Partial<Usage['limits'][number]> = {}): Usage['limits'][number] => ({
  kind: 'week',
  name: null,
  model: null,
  share: 0.62,
  resets_at: '2026-10-23T08:00:00Z',
  ...over,
});

/** The week's usage at 62 %, with the week's limit and two products, nothing to pre-approve, each test's own fields over it. */
export const usageOf = (over: Partial<Usage> = {}): Usage => ({
  share: 0.62,
  stops_at: 0.9,
  as_of: null,
  limits: [usageLimit()],
  products: [
    { name: 'Workbench', share: 0.7 },
    { name: 'Sketchpad', share: 0.3 },
  ],
  ahead: null,
  ...over,
});
