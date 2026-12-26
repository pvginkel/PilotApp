/**
 * A chart shown with some of its color's values lit (F164.4), by hand (F164.1): the box it stands in
 * takes a property a muted value, which every mark of that value is drawn under (`palette.ts`,
 * `valueShown`; dashboard.css, `--shown`), those a later paint draws among them. So the legend, over
 * which the pointer goes from label to label, draws no mark anew.
 */

import type { Lit, LitValue } from '@/lib/dashboard/lit';
import { shownProperty } from '@/lib/dashboard/palette';

/** How much of a muted value shows. */
const MUTED = '0.3';

/** Shows the marks in `chart` of the color's `values`, in their order, with `lit` lit. */
export function paintLit(chart: HTMLElement, values: readonly LitValue[], lit: Lit): void {
  values.forEach((value, index) => {
    if (lit === null || lit.has(value)) chart.style.removeProperty(shownProperty(index));
    else chart.style.setProperty(shownProperty(index), MUTED);
  });
}
