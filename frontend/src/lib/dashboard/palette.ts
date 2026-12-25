/**
 * The categorical palette on the dashboard's charts and their legend (dashboard.css, `--series-0` to
 * `--series-19`): a color's value takes the hue of its place in the answer's order, and the values
 * folded into one the muted `--series-other`. Pure, with no DOM.
 */

/** The categorical palette's size. */
const SERIES = 20;

/** The color's values folded into one, and in the rows a bar no color splits. */
export const OTHERS = 'var(--series-other)';

/** The fill of the color's value at `index` in its order, `others` the count of values folded into it. */
export const valueFill = (others: number, index: number): string => (others > 0 ? OTHERS : `var(--series-${index % SERIES})`);
