/** When a tile's badge is tinted (F1.4), which brings the amber dot on the way back to the list (F98.7): one of its items urgent, and the badge no ring. */

import { expect, test } from 'vitest';
import { isTinted } from '@/hooks/use-projects';

test.each([
  ['whose item is not urgent', { count: 1, urgent: false, folded: 0 }, false],
  ['with an urgent item', { count: 1, urgent: true, folded: 0 }, true],
  ['whose only item is folded, a blue ring, urgent or not', { count: 1, urgent: true, folded: 1 }, false],
  ['with an urgent item, another of its items folded', { count: 2, urgent: true, folded: 1 }, true],
])('A badge %s: %j is tinted: %s', (_, badge, tinted) => {
  expect(isTinted(badge)).toBe(tinted);
});
