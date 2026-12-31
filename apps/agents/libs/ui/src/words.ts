/**
 * How the week's usage and an overrule of its halt read (STATUS-4): the ring's name and the plan's limits in its
 * popover (F196.2, F196.4), a share and the age of the figures, on the gold bar too, and the overrule's button
 * and toast, at the halt (F135.2) and ahead of it (F196.5).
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

interface OverruleWords {
  /** The button's words. */
  label: string;
  /** What it does: the gold bar's button's title, and its toast once made. */
  does: string;
}

/** An overrule of the week's halt, as its button and its toast say it: the allowance, its target a fraction, or run-out, to the wall. */
export function overruleWords(kind: OverruleKind, target: number | null): OverruleWords {
  switch (kind) {
    case 'allowance': {
      // The API gives the allowance its target.
      const to = sharePercent(target!);
      return { label: `Go on to ${to}`, does: `Work items go on until ${to} of the week’s quota is used.` };
    }
    case 'run_out':
      return { label: 'Run it out', does: 'Work items go on until the week’s quota runs out.' };
    default: {
      const unknown: never = kind;
      return { label: String(unknown), does: String(unknown) };
    }
  }
}
