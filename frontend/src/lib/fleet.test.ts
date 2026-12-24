/** KubeCoder's order of the fleet's environments (F177.3), which every list of them has. */

import { expect, test } from 'vitest';
import { inOrder } from '@/lib/fleet';
import { environment } from '@/testing/fleet';

test('KubeCoder’s order is the label, its numbers as numbers, then the id, an environment with no name by its id', () => {
  const fleet = [
    environment('camp-d', { name: 'camp-2', managed_by: 'pilot', status: 'error' }),
    environment('camp-c', { name: null }),
    environment('camp-a', { name: 'camp-10' }),
    environment('camp-b', { name: 'camp-2' }),
  ];
  expect(inOrder(fleet).map((each) => each.env_id)).toEqual(['camp-b', 'camp-d', 'camp-a', 'camp-c']);
});
