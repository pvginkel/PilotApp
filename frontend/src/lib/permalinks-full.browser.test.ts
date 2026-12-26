/** A text's links of Pilot's own as the full ones, the form a copy hands out (F185.4), by what each is read as. That a reply's copy reads them is tests/chat/chat-tab/chat-tab.spec.ts's. */

import { expect, test } from 'vitest';
import { withFullLinks } from '@/lib/permalinks';
import { readOf, TENT } from '@/testing/things';

test('each link of Pilot’s own in a text is the full one, its thing’s current link, and any other link as written', () => {
  // The brain's short link: the ids alone.
  const short = `${window.location.origin}/projects/camping/items/3`;
  const read = readOf(TENT, short);
  expect(withFullLinks(`Answer [the tent](${short}) first, then ${short}. See https://example.com/tents.`, [read, read])).toBe(
    `Answer [the tent](${TENT.link}) first, then ${TENT.link}. See https://example.com/tents.`,
  );
});
