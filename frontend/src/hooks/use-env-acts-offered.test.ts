/** What a press on an environment is told where the fleet has moved on since its row was drawn (F177.12); that it toasts and sends nothing is env-buttons.browser.test.tsx's and env-rename.browser.test.tsx's. */

import { expect, test } from 'vitest';
import { offeredIn } from '@/hooks/use-env-acts';
import { environment } from '@/testing/fleet';

test('a verb on an environment the fleet no longer holds, or that its state no longer offers, is told why not; one still offered is told the environment as it is now', () => {
  const drawn = environment('lab-1', { name: 'Named' });
  const as = (status: typeof drawn.status) => ({ read: true, environments: [environment('lab-2'), { ...drawn, name: 'Renamed', status }] });
  expect(offeredIn({ read: true, environments: [environment('lab-2')] }, drawn, 'start')).toBe('Named is no longer in the fleet.');
  expect(offeredIn(as('stopped'), drawn, 'stop')).toBe('Renamed is stopped now — Stop is no longer offered on it.');
  expect(offeredIn(as('deleting'), drawn, 'rename')).toBe('Renamed is deleting now — Rename is no longer offered on it.');
  expect(offeredIn(as('stopping'), drawn, 'rename')).toEqual({ ...drawn, name: 'Renamed', status: 'stopping' });
});
