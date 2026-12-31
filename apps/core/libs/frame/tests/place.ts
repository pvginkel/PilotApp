/** A place that the shell tells a frame of, invented, each test's own fields over it. */

import type { Place } from '../src/words';

export const place = (over: Partial<Place> = {}): Place => ({
  move: 4,
  href: '/harbour/ships',
  note: {},
  key: 'ships',
  index: 7,
  arrival: 'opened',
  ...over,
});
