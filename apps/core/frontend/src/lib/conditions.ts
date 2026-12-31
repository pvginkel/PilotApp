/**
 * What the gold bar writes of a condition that Core has (apps/core/docs/what-stands.md): its words are the app's and
 * finished, but for the moments in them, which are written here in the clock of whoever reads. Nothing here knows one
 * condition from another.
 */

import { clockFormat, formatTime } from 'pilot-ui';
import type { components } from '@/lib/api/generated/types';

export type Condition = components['schemas']['ShownConditionsSchema.0b1facc.ShownConditionSchema'];

/** A moment by the clock, with its date where it isn't of the reader's `today` (`useToday()`). */
const momentOf = (at: string, today: string): string => formatTime(at, clockFormat(at, today));

/** Since when it holds. */
export const sinceOf = ({ since }: Condition, today: string): string => momentOf(since, today);

/** The rest of its line, behind since when it holds. */
export const detailOf = ({ detail }: Condition, today: string): string =>
  detail.map((part) => (typeof part === 'string' ? part : momentOf(part.at, today))).join('');
