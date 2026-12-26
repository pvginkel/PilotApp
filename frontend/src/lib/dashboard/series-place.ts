/** Where a moment falls on the axis of a series (F163.3; the mockup's `series.js`, `posOf`). Pure, with no DOM. */

import type { Series } from './series-layout';

/**
 * Where a moment, in epoch milliseconds, falls on the axis of `series`, in points from its start, a
 * point's middle at its place and a half: over time within the point that holds it, or at the start of
 * the next one; in order at the first point no earlier. None past the axis' ends, and where no time
 * falls on it, on a weekday's or an hour's.
 */
export function placing({ presentation, points }: Series): (at: number) => number | null {
  if (presentation === 'order') {
    const places = points.map(({ axis }) => Date.parse(axis!));
    return (at) => {
      const index = places.findIndex((place) => place >= at);
      return index < 0 ? null : index;
    };
  }
  if (points.some((point) => point.starts_at === null || point.ends_at === null)) return () => null;
  const spans = points.map((point) => [Date.parse(point.starts_at!), Date.parse(point.ends_at!)] as const);
  return (at) => {
    const index = spans.findIndex(([, end]) => at < end);
    if (index < 0) return null;
    const [start, end] = spans[index];
    if (at < start) return index === 0 ? null : index;
    return index + (at - start) / (end - start);
  };
}
