/**
 * How the week's usage and an overrule of its halt read (STATUS-4): the ring's name and the plan's limits in its
 * popover (F196.2, F196.4), a share and the age of the figures, and the overrule's button ahead of the halt (F196.5).
 */

import { clockFormat, formatTime } from 'pilot-ui';
import type { OverruleKind, UsageLimit } from './usage';

const PERCENT = new Intl.NumberFormat('en-GB', { style: 'percent', maximumFractionDigits: 0 });

/** A used share, a fraction, as every screen shows it: "62%". */
export const sharePercent = (share: number) => PERCENT.format(share);

/** The age of a stale reading's figures, "as of 14:20", dated for an earlier day than the viewer's `today` (D102). */
export function asOf(takenAt: string, today: string): string {
  return `as of ${formatTime(takenAt, clockFormat(takenAt, today))}`;
}

/** The usage ring's accessible name, its share of the week's quota a fraction, none where there is none to show (F196.2). */
export function usageRingLabel(share: number | null): string {
  return `The week’s usage: ${share === null ? 'no figure to show' : `${sharePercent(share)} of the quota`}`;
}

/**
 * One of the plan's limits by its name in the usage ring's popover (F196.4): one that Pilot has no words for
 * under the usage endpoint's own name, or with none as another limit, with its model's where it has one.
 */
export function usageLimitName(limit: UsageLimit): string {
  const kind = limit.kind;
  switch (kind) {
    case 'week':
      return 'Week, all models';
    case 'week_model':
      return `Week, ${limit.model}`;
    case 'five_hour':
      return 'Five hours';
    case 'other': {
      const name = limit.name ?? 'Another limit';
      return limit.model === null ? name : `${name}, ${limit.model}`;
    }
    default: {
      const unknown: never = kind;
      return String(unknown);
    }
  }
}

/** The button of an overrule of the week's halt: the allowance's, its target a fraction, or the one of a run-out, to the wall. */
export function overruleLabel(kind: OverruleKind, target: number | null): string {
  switch (kind) {
    case 'allowance':
      // The API gives the allowance its target.
      return `Go on to ${sharePercent(target!)}`;
    case 'run_out':
      return 'Run it out';
    default: {
      const unknown: never = kind;
      return String(unknown);
    }
  }
}
