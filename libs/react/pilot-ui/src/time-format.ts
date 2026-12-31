/**
 * A time's words as every screen gives them (F114), in the browser's time zone. An API holds it in UTC.
 */

const CLOCK = new Intl.DateTimeFormat('en-GB', { hour: '2-digit', minute: '2-digit' });
const WEEKDAY = new Intl.DateTimeFormat('en-GB', { weekday: 'short' });
const WEEKDAY_DAY = new Intl.DateTimeFormat('en-GB', { weekday: 'short', day: 'numeric', month: 'short' });

const FORMATS = {
  /** The day and the month: "19 Oct". */
  day: new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short' }),
  /** The weekday, for a time within the week: "Thu". */
  weekday: WEEKDAY,
  /** The hour and the minute, for a time of today, or one under its date: "14:05". */
  clock: CLOCK,
  /** The day, the month, the hour and the minute, for another day's time where the clock alone shows today's: "29 Oct, 14:05". */
  dated: new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }),
  /** The weekday and the clock, for a time within the week: "Thu 10:00". */
  weekclock: { format: (date: Date) => `${WEEKDAY.format(date)} ${CLOCK.format(date)}` },
  /** The weekday, the day, the month and the clock: "Mon 23 Nov 02:07". */
  weekdated: { format: (date: Date) => `${WEEKDAY_DAY.format(date)} ${CLOCK.format(date)}` },
  /** The date and the time: "22 Oct 2026, 14:05". */
  stamp: new Intl.DateTimeFormat('en-GB', { dateStyle: 'medium', timeStyle: 'short' }),
  /** The whole stamp, a time's tooltip. */
  full: new Intl.DateTimeFormat('en-GB', { dateStyle: 'full', timeStyle: 'long' }),
};

export type TimeFormat = keyof typeof FORMATS;

export function formatTime(at: string, format: TimeFormat): string {
  return FORMATS[format].format(new Date(at));
}

/** The clock alone for a time on the viewer's `today` (`useToday()`), the date with it for another day's. */
export function clockFormat(at: string, today: string): 'clock' | 'dated' {
  return new Date(at).toDateString() === today ? 'clock' : 'dated';
}

/** A usage limit's reset (F196.4): the weekday and the clock from the viewer's `today` on for a week, the day and the month with the clock beyond, and for one that has passed. */
export function resetFormat(at: string, today: string): 'weekclock' | 'dated' {
  const days = -daysBefore(at, today);
  return days >= 0 && days < 7 ? 'weekclock' : 'dated';
}

/** How many days the day of `at` lies before the viewer's `today`. */
export function daysBefore(at: string, today: string): number {
  const day = new Date(at);
  day.setHours(0, 0, 0, 0);
  return Math.round((new Date(today).getTime() - day.getTime()) / 86_400_000);
}
