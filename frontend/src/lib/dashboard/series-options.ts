/**
 * What a series offers in Options (F164.2; the mockup's `series.js`, `seriesOptions`, and
 * `options.js`), of the points in view: which parts it cannot draw, and why, one it cannot being
 * greyed with its setting kept; what the automatic choice of its dots chose; and the kinds of marker it
 * has, each with its count in view. Pure, with no DOM; the kinds are the catalogue's.
 */

import type { Words } from './describe';
import { whole } from './figures';
import { AUTO_DOTS, dotsInView, kindOf } from './series-draws';
import type { Series } from './series-layout';
import { markerKinds, placedMarkers } from './series-markers';
import type { ViewState } from './state';

type Draw = ViewState['draw'];
type Panel = Series['measures'][number];

const bandDrawn = ({ band }: Panel) => band !== null && band.some((quartiles) => quartiles !== null);

/** Why `view` cannot draw the band: none of its panels has one, or none has read what it draws from. */
const noBand = (view: Series) => (view.measures.every(({ band }) => band === null) ? 'No panel here has a band' : 'Too few items here for the band’s length');

/** Why `view` cannot draw each of its parts; none for one it can. */
export function undrawable(view: Series, draw: Draw): Record<keyof Draw, string | null> {
  const { measures, points } = view;
  if (points.length === 0) {
    const nothing = 'Nothing here to draw';
    return { cols: nothing, dots: nothing, med: nothing, band: nothing };
  }
  const banded = measures.some(bandDrawn);
  return {
    cols: measures.some(({ kind }) => kind === 'column') ? null : 'No measure here draws columns: a sum does',
    dots: measures.some((panel) => kindOf(panel, draw) !== 'column') ? null : 'No panel here draws dots: a sum draws columns',
    med: banded || measures.some(({ median }) => median !== null) ? null : 'No panel here has a median',
    band: banded ? null : noBand(view),
  };
}

/** What the automatic choice of the dots chose for `view`, and why; none where they are picked. */
export function dotsChosen(view: Series, draw: Draw): string | null {
  if (draw.dots !== null) return null;
  const count = dotsInView(view, draw);
  return count <= AUTO_DOTS ? `Automatic: ${whole(count)} ${count === 1 ? 'dot' : 'dots'} in view, so every one` : `Automatic: ${whole(count)} dots in view, more than ${whole(AUTO_DOTS)}, so the outliers alone`;
}

/** A kind of marker a series has. */
interface MarkerKind {
  key: string;
  label: string;
  line: string;
  /** Its markers in view. */
  count: number;
}

/** The kinds of the markers of `series`, in the catalogue's order, counted in `view`, what of it is in view. */
export function markersOf(series: Series, view: Series, words: Pick<Words, 'dimensions'>): MarkerKind[] {
  const inView = placedMarkers(view);
  return markerKinds(words)
    .filter(({ key }) => series.markers.some(({ kind }) => kind === key))
    .map(({ key, label, line }) => ({ key, label, line, count: inView.filter(({ marker }) => marker.kind === key).length }));
}

/** The kinds of marker shown, of those of the catalogue, once `kind` is turned over; none for every one. */
export function turnedOver(shown: ViewState['markers'], kind: string, words: Pick<Words, 'dimensions'>): ViewState['markers'] {
  const all = markerKinds(words).map(({ key }) => key);
  const next = all.filter((key) => (shown === null || shown.includes(key)) !== (key === kind));
  return next.length === all.length ? null : next;
}
