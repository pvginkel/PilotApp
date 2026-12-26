/** A time's words (F114): which of its forms a chat's row (F178.2) and a dated clock take, how long something took (F26.17), and how long until a due time (F27.2). */

import { describe, expect, test } from 'vitest';
import { clockFormat, dueWords, formatTime, rowFormat, took } from '@/lib/utils/time-format';

/** Tuesday 20 October 2026 at 11:00 in Amsterdam, the zone the suite reads its clocks in. */
const AT = '2026-10-20T09:00:00Z';
/** The day `days` days after it, as `useToday()` gives it. */
const later = (days: number) => new Date(2026, 9, 20 + days, 12).toDateString();

describe('A time on a later day', () => {
  test.each([
    [0, '11:00'],
    [1, 'Tue'],
    [6, 'Tue'],
    [7, '20 Oct'],
  ])('on a chat’s row %i days on is the clock today, the weekday within the week, the day and the month beyond', (days, words) => {
    expect(formatTime(AT, rowFormat(AT, later(days)))).toBe(words);
  });

  test('is a week on the day and the month too where the clocks went forward in it, an hour short of seven days', () => {
    const march = '2026-03-24T10:00:00Z';
    expect(formatTime(march, rowFormat(march, new Date(2026, 2, 31, 12).toDateString()))).toBe('24 Mar');
  });

  test('is the clock alone today, and has its date with it once that is an earlier day', () => {
    expect(formatTime(AT, clockFormat(AT, later(0)))).toBe('11:00');
    expect(formatTime(AT, clockFormat(AT, later(1)))).toBe('20 Oct, 11:00');
  });
});

test.each([
  [59, '<1m'],
  [1380, '23m'],
  [3600, '1h 00m'],
  [6000, '1h 40m'],
])('%i seconds took minutes, and hours and minutes from an hour on: %s', (seconds, words) => {
  expect(took(seconds)).toBe(words);
});

const MINUTE = 60_000;
const [HOUR, DAY] = [60 * MINUTE, 24 * 60 * MINUTE];

test.each([
  ['Due in 7 minutes', 7 * MINUTE + 20_000],
  ['Due in 5 hours', 5 * HOUR + MINUTE],
  ['Due in 3 days', 3 * DAY + HOUR],
  ['Due in 2 weeks', 14 * DAY + HOUR],
  ['Due now', 40_000],
  ['Due 5 minutes ago', -5 * MINUTE + 10_000],
])('a due time reads in one coarse unit, and as now under a minute: %s', (words, left) => {
  expect(dueWords(left)).toBe(words);
});
