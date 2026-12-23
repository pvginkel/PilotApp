/**
 * A time's words as every screen gives them (F114), in the browser's time zone. The record and the
 * API hold it in UTC.
 */

const CLOCK = new Intl.DateTimeFormat('en-GB', { hour: '2-digit', minute: '2-digit' });
const WEEKDAY = new Intl.DateTimeFormat('en-GB', { weekday: 'short' });
const WEEKDAY_DAY = new Intl.DateTimeFormat('en-GB', { weekday: 'short', day: 'numeric', month: 'short' });

const FORMATS = {
  /** The day and the month, as a finished project's tab shows them. */
  day: new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short' }),
  /** The weekday, as a chat's row shows a time within the week. */
  weekday: WEEKDAY,
  /** The hour and the minute, as the timeline shows them under its date dividers. */
  clock: CLOCK,
  /** The day, the month, the hour and the minute: a time of an earlier day where the clock alone shows today's. */
  dated: new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }),
  /** The weekday and the clock, as a usage limit's reset within the week shows: "Thu 10:00". */
  weekclock: { format: (date: Date) => `${WEEKDAY.format(date)} ${CLOCK.format(date)}` },
  /** The weekday, the day, the month and the clock, as a chat's Stopped and Resumed dividers show an earlier day's time: "Mon 23 Nov 02:07". */
  weekdated: { format: (date: Date) => `${WEEKDAY_DAY.format(date)} ${CLOCK.format(date)}` },
  /** The date and the time, as a finished timeline's end divider shows them. */
  stamp: new Intl.DateTimeFormat('en-GB', { dateStyle: 'medium', timeStyle: 'short' }),
  /** The whole stamp, a time's tooltip. */
  full: new Intl.DateTimeFormat('en-GB', { dateStyle: 'full', timeStyle: 'long' }),
};

export type TimeFormat = keyof typeof FORMATS;

export function formatTime(at: string, format: TimeFormat): string {
  return FORMATS[format].format(new Date(at));
}

/** The clock alone for a time on the viewer's `today` (`useToday()`), the date with it for an earlier day's. */
export function clockFormat(at: string, today: string): 'clock' | 'dated' {
  return new Date(at).toDateString() === today ? 'clock' : 'dated';
}

/** A chat's Stopped or Resumed divider's time (F180.2): the clock alone for a time on the viewer's `today`, the weekday and the date with it for an earlier day's. */
export function dividerFormat(at: string, today: string): 'clock' | 'weekdated' {
  return new Date(at).toDateString() === today ? 'clock' : 'weekdated';
}

/** A chat row's time (F178.2): the clock for a time on the viewer's `today`, the weekday within the week, the day and the month beyond. */
export function rowFormat(at: string, today: string): 'clock' | 'weekday' | 'day' {
  const days = daysBefore(at, today);
  return days < 1 ? 'clock' : days < 7 ? 'weekday' : 'day';
}

/** A usage limit's reset (F196.4): the weekday and the clock from the viewer's `today` on for a week, the day and the month with the clock beyond, and for one that has passed. */
export function resetFormat(at: string, today: string): 'weekclock' | 'dated' {
  const days = -daysBefore(at, today);
  return days >= 0 && days < 7 ? 'weekclock' : 'dated';
}

/** How many days the day of `at` lies before the viewer's `today`. */
function daysBefore(at: string, today: string): number {
  const day = new Date(at);
  day.setHours(0, 0, 0, 0);
  return Math.round((new Date(today).getTime() - day.getTime()) / 86_400_000);
}

/** How long something took, from whole seconds, as the full debrief and a debrief's notice show it: "<1m", "17m", "1h 40m". */
export function took(seconds: number): string {
  if (seconds < 60) return '<1m';
  const minutes = Math.round(seconds / 60);
  if (minutes < 60) return `${minutes}m`;
  return `${Math.floor(minutes / 60)}h ${String(minutes % 60).padStart(2, '0')}m`;
}
