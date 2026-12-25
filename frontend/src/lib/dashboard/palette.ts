/**
 * The categorical palette on the dashboard's charts and their legend (dashboard.css, `--series-0` to
 * `--series-19`): a color's value takes the hue of its place in the answer's order, and the values
 * folded into one the muted `--series-other`. Each value's marks say which value they are of by its
 * `--shown`, so that the legend mutes them all at once on the box they stand in (`lit-paint.ts`). Pure,
 * with no DOM.
 */

/** The categorical palette's size. */
const SERIES = 20;

/** The color's values folded into one, and in the rows a bar no color splits. */
export const OTHERS = 'var(--series-other)';

/** The fill of the color's value at `index` in its order, `others` the count of values folded into it. */
export const valueFill = (others: number, index: number): string => (others > 0 ? OTHERS : `var(--series-${index % SERIES})`);

/** The property of the chart's box that holds how much the color's value at `index` shows, there while it is muted. */
export const shownProperty = (index: number): string => `--lit-${index}`;

/** What the marks of the color's value at `index` take as their `--shown` (dashboard.css). */
export const valueShown = (index: number): string => `var(${shownProperty(index)})`;
