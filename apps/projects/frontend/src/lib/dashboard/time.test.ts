/**
 * The time picker's words (F162.2): a bound typed in it, day first or ISO, and the time a view reads,
 * exactly.
 */

import { expect, test } from 'vitest';
import { boundKey, boundText, exactWords, inOrder, parseBound, startedWords } from '@/lib/dashboard/time';

test('a bound is typed day first or ISO, a time of day after it or none, a day with no year this year’s; anything else reads as none', () => {
  const read = (text: string) => {
    const bound = parseBound(text, 2026);
    return bound == null ? bound : boundKey(bound);
  };
  expect(read('12 Nov 2026')).toBe('2026-11-12');
  expect(read('12 november 2026')).toBe('2026-11-12');
  expect(read('12 Nov')).toBe('2026-11-12');
  expect(read('12-11-2026')).toBe('2026-11-12');
  expect(read('12/11')).toBe('2026-11-12');
  expect(read('12.11.26')).toBe('2026-11-12');
  expect(read('2026-11-12')).toBe('2026-11-12');
  expect(read(' 12 Nov 2026  11:00 ')).toBe('2026-11-12T11:00');
  expect(read('2026-11-12T08:05')).toBe('2026-11-12T08:05');
  expect(read('12/11 8.30')).toBe('2026-11-12T08:30');
  expect(read('3 okt')).toBe('2026-10-03');
  expect(read('')).toBeNull();
  expect(read('   ')).toBeNull();
  for (const wrong of ['31 Nov 2026', '2026-13-01', '12 Nox', 'yesterday', '12 Nov 24:00', '12 Nov 11:60', '11:00']) expect(read(wrong), wrong).toBeUndefined();
  expect(boundText(parseBound('2026-11-12', 2026)!)).toBe('12 Nov 2026');
  expect(boundText(parseBound('12/11 8:30', 2026)!)).toBe('12 Nov 2026 08:30');
});

test('a range holds a moment where it starts before it ends, an end that is a day holding it whole', () => {
  const bound = (text: string) => parseBound(text, 2026)!;
  expect(inOrder(bound('12 Nov'), bound('12 Nov'))).toBe(true);
  expect(inOrder(bound('12 Nov 17:00'), bound('12 Nov'))).toBe(true);
  expect(inOrder(bound('12 Nov 11:00'), bound('12 Nov 11:00'))).toBe(false);
  expect(inOrder(bound('13 Nov'), bound('12 Nov'))).toBe(false);
  expect(inOrder(bound('13 Nov'), bound('13 Nov 00:00'))).toBe(false);
  expect(inOrder(bound('13 Nov'), bound('13 Nov 00:01'))).toBe(true);
});

test('the time a view reads reads exactly in the zone, two spans that touch one, an end past now “now” but for a range’s own', () => {
  const now = new Date('2026-11-27T12:00:00Z');
  const zone = 'Europe/Amsterdam';
  expect(exactWords(null, zone, false, now)).toBe('All time');
  expect(exactWords([], zone, false, now)).toBeNull();
  expect(exactWords([{ start: '2026-11-26T10:00:00Z', end: '2026-12-03T10:00:00Z' }], zone, false, now)).toBe('Thu 26 Nov 2026 11:00 – now, Europe/Amsterdam');
  expect(
    exactWords(
      [
        { start: '2026-11-12T10:00:00Z', end: '2026-11-19T10:00:00Z' },
        { start: '2026-11-19T10:00:00Z', end: '2026-11-26T10:00:00Z' },
      ],
      zone,
      false,
      now,
    ),
  ).toBe('Thu 12 Nov 2026 11:00 – Thu 26 Nov 2026 11:00, Europe/Amsterdam');
  expect(exactWords([{ start: null, end: '2026-12-07T23:00:00Z' }], zone, true, now)).toBe('The start – Tue 8 Dec 2026 00:00, Europe/Amsterdam');
  expect(startedWords('2026-11-26T10:00:00Z', zone, now)).toBe('Thu 26 Nov 11:00');
  expect(startedWords('2025-12-31T23:30:00Z', zone, now)).toBe('Thu 1 Jan 00:30');
});
