/**
 * What the events under a series are read of (F164.6): its points and its scope, and nothing else of the
 * view. What the page's other reads are keyed by is state.test.ts's.
 */

import { expect, test } from 'vitest';
import { eventsKey, readState } from '@/lib/dashboard/state';

test('The events are read of the points and the scope, and of no figure, color, focus, band or look', () => {
  const scope = 't=all&by=project&p=time,day&dr=psession:4&c=source:interactive&b=misses';
  const more = '&m=cost.sum&m=calls.count&col=model&d=items&sel=p1&f=psession:4&rel=1&mk=none&dw=cols:off&roll=5,5&ev=-api_error&z=1,2';
  expect(eventsKey(readState(`${scope}${more}`))).toBe(scope);
  expect(eventsKey(readState(scope))).toBe(scope);
});
