/** A time's words (F114): each of its forms, and which of them a dated clock and a usage limit's reset (F196.4) take. */

import { describe, expect, test } from 'vitest';
import { clockFormat, daysBefore, formatTime, resetFormat } from './time-format';

/** Tuesday 20 October 2026 at 11:00 in Amsterdam, the zone the suite reads its clocks in. */
const AT = '2026-10-20T09:00:00Z';
/** The day `days` days after it, as `useToday()` gives it. */
const later = (days: number) => new Date(2026, 9, 20 + days, 12).toDateString();

test.each([
  ['day', '20 Oct'],
  ['weekday', 'Tue'],
  ['clock', '11:00'],
  ['dated', '20 Oct, 11:00'],
  ['weekclock', 'Tue 11:00'],
  ['weekdated', 'Tue 20 Oct 11:00'],
  ['stamp', '20 Oct 2026, 11:00'],
] as const)('A time as %s reads %s', (format, words) => {
  expect(formatTime(AT, format)).toBe(words);
});

test('A dated clock is the clock alone today, and has its date with it once that is an earlier day', () => {
  expect(formatTime(AT, clockFormat(AT, later(0)))).toBe('11:00');
  expect(formatTime(AT, clockFormat(AT, later(1)))).toBe('20 Oct, 11:00');
});

test.each([
  [0, 'Tue 11:00'],
  [-6, 'Tue 11:00'],
  [-7, '20 Oct, 11:00'],
  [1, '20 Oct, 11:00'],
])('A reset is the weekday and the clock from today on for a week, and has its date beyond and once it has passed: today %i days after it', (days, words) => {
  expect(formatTime(AT, resetFormat(AT, later(days)))).toBe(words);
});

describe('The days between a time and the viewer’s today', () => {
  test('are those of the calendar, whatever the hour', () => {
    // 23:30 and 00:30 in Amsterdam.
    expect(daysBefore('2026-10-19T21:30:00Z', later(0))).toBe(1);
    expect(daysBefore('2026-10-19T22:30:00Z', later(0))).toBe(0);
    expect(daysBefore(AT, later(-2))).toBe(-2);
  });

  test('are seven for a week in which the clocks went forward, an hour short of seven days', () => {
    expect(daysBefore('2026-03-24T10:00:00Z', new Date(2026, 2, 31, 12).toDateString())).toBe(7);
  });
});
