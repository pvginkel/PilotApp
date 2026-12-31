/**
 * What this app alone says of a time, beside the words that every screen gives one (`formatTime()` of
 * pilot-ui): the format that a chat's row and its dividers take, how long something took, and how long until
 * a due time.
 */

import { daysBefore } from 'pilot-ui';

/** A chat's Stopped or Resumed divider's time (F180.2): the clock alone for a time on the viewer's `today`, the weekday and the date with it for an earlier day's. */
export function dividerFormat(at: string, today: string): 'clock' | 'weekdated' {
  return new Date(at).toDateString() === today ? 'clock' : 'weekdated';
}

/** A chat row's time (F178.2): the clock for a time on the viewer's `today`, the weekday within the week, the day and the month beyond. */
export function rowFormat(at: string, today: string): 'clock' | 'weekday' | 'day' {
  const days = daysBefore(at, today);
  return days < 1 ? 'clock' : days < 7 ? 'weekday' : 'day';
}

/** How long something took, from whole seconds, as the full debrief and a debrief's notice show it: "<1m", "17m", "1h 40m". */
export function took(seconds: number): string {
  if (seconds < 60) return '<1m';
  const minutes = Math.round(seconds / 60);
  if (minutes < 60) return `${minutes}m`;
  return `${Math.floor(minutes / 60)}h ${String(minutes % 60).padStart(2, '0')}m`;
}

const MINUTE = 60_000;
/** The coarse units, the largest count each is used for before the next takes over. */
const UNITS: [string, number, number][] = [
  ['minute', MINUTE, 60],
  ['hour', 60 * MINUTE, 24],
  ['day', 24 * 60 * MINUTE, 7],
  ['week', 7 * 24 * 60 * MINUTE, Infinity],
];

function coarse(span: number): string {
  // The last unit has no bound.
  const [unit, size] = UNITS.find(([, each, below]) => Math.round(span / each) < below)!;
  const count = Math.round(span / size);
  return `${count} ${unit}${count === 1 ? '' : 's'}`;
}

/** How long until a due time, `left` in milliseconds: "Due in 7 minutes", "Due now" under a minute either side, "Due 5 minutes ago". */
export function dueWords(left: number): string {
  if (Math.abs(left) < MINUTE) return 'Due now';
  return left > 0 ? `Due in ${coarse(left)}` : `Due ${coarse(-left)} ago`;
}
