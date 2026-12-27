/**
 * What of a series is drawn (F164.2), from the state's `dw=` and the answer at hand: the columns, the
 * medians, the band and which dots. Where no dots are picked they are automatic, every one up to 200
 * in view and the outliers alone past that, by the panel that would draw the most. With the columns
 * off a sum is drawn as a measure that does not sum, a point a bucket. Pure, with no DOM.
 */

import type { Series } from './series-layout';
import type { ViewState } from './state';

type Draw = ViewState['draw'];
type Panel = Series['measures'][number];

/** The dots in view up to which the automatic choice draws every one. */
export const AUTO_DOTS = 200;

/** What is drawn, the dots' choice made. */
export type Draws = Draw & { dots: NonNullable<Draw['dots']> };

/** What a panel is drawn as: columns, a point a bucket, or its items' dots. */
export const kindOf = (panel: Panel, { cols }: Pick<Draw, 'cols'>): Panel['kind'] => (panel.kind === 'column' && !cols ? 'point' : panel.kind);

/** The dots in view: the most one panel would draw. */
export function dotsInView(series: Series, draw: Draw): number {
  const counts = series.measures.map((panel, j) => {
    switch (kindOf(panel, draw)) {
      case 'items':
        return panel.dots?.length ?? 0;
      case 'point':
        return series.points.filter((point) => point.values[j] !== null).length;
      default:
        return 0;
    }
  });
  return Math.max(0, ...counts);
}

/** What `draw` draws of `series`. */
export const drawsOf = (series: Series, draw: Draw): Draws => ({ ...draw, dots: draw.dots ?? (dotsInView(series, draw) <= AUTO_DOTS ? 'all' : 'out') });
