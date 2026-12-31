/** What the page writes of a condition's moments (conditions.ts), in the clock of whoever reads. */

import { expect, test } from 'vitest';
import { condition } from '@/testing/conditions';
import { detailOf, sinceOf } from './conditions';

const THAT_DAY = new Date('2026-10-20T14:00:00Z').toDateString();
const THE_DAY_AFTER = new Date('2026-10-21T14:00:00Z').toDateString();

test('Since when it holds is by the clock, and with the date once that is another day', () => {
  const fog = condition({ since: '2026-10-20T10:00:00Z' });
  expect(sinceOf(fog, THAT_DAY)).toBe('12:00');
  expect(sinceOf(fog, THE_DAY_AFTER)).toBe('20 Oct, 12:00');
});

test('The parts of its line stand one behind the other as they are, each moment among them written', () => {
  const fog = condition({ detail: ['It lifted at ', { at: '2026-10-20T11:20:00Z' }, ' and was back by ', { at: '2026-10-20T22:05:00+02:00' }, ', thicker. '] });
  expect(detailOf(fog, THAT_DAY)).toBe('It lifted at 13:20 and was back by 22:05, thicker. ');
  expect(detailOf(fog, THE_DAY_AFTER)).toBe('It lifted at 20 Oct, 13:20 and was back by 20 Oct, 22:05, thicker. ');
  expect(detailOf(condition({ detail: ['No ship sails.'] }), THAT_DAY)).toBe('No ship sails.');
});
