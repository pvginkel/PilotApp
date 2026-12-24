/**
 * A time on the dashboard (F160.11): day first in the engine's zone, whatever the zone it is read in,
 * the month's short name the page's own and a 24-hour clock, the year where it is not this one.
 */

import { expect, test } from 'vitest';
import { dayTime } from '@/lib/dashboard/dates';

test('a time reads its day and its time of day in the zone given, day first on a 24-hour clock', () => {
  const now = new Date('2026-11-26T12:00:00Z');
  expect(dayTime('2026-11-07T08:52:00Z', 'Europe/Amsterdam', now)).toBe('7 Nov 09:52');
  expect(dayTime('2026-11-07T08:52:00Z', 'America/New_York', now)).toBe('7 Nov 03:52');
  expect(dayTime('2026-09-01T22:05:30Z', 'Europe/Amsterdam', now)).toBe('2 Sep 00:05');
  expect(dayTime('2026-07-14T11:00:00Z', 'Europe/Amsterdam', now)).toBe('14 Jul 13:00');
});

test('a time of another year than now’s in the zone reads its year after its month', () => {
  expect(dayTime('2025-12-31T23:30:00Z', 'Europe/Amsterdam', new Date('2026-11-26T12:00:00Z'))).toBe('1 Jan 00:30');
  expect(dayTime('2025-12-31T22:30:00Z', 'Europe/Amsterdam', new Date('2026-11-26T12:00:00Z'))).toBe('31 Dec 2025 23:30');
});
