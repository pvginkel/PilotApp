/** A series' plot as it is painted (series-paint.ts), by its parts. */

import type { Locator } from 'vitest/browser';

/** What of a mounted screen the parts are found by. */
type Found = Pick<Locator, 'getByTestId'>;

/**
 * A series' panel `index`: its scale's figures, from 0 up; its paths, one a hue, its columns and its dots; its line over time; its
 * band and the rolling median through it; the peers' median, its line and its name; and the outliers' rings, a path for them all.
 */
export function panelOf(screen: Found, index: number) {
  const panel = screen.getByTestId('dashboard.series.panel').nth(index);
  return {
    scale: panel.getByTestId('dashboard.series.scale'),
    columns: panel.css('path.column'),
    dots: panel.css('path.dot'),
    line: panel.css('path.pline'),
    band: panel.css('path.band'),
    rolling: panel.css('path.bandmed'),
    median: panel.css('line.medline'),
    medianName: panel.getByTestId('dashboard.series.median'),
    rings: panel.css('path.outring'),
  };
}

/** How many marks each path of `marks` draws, columns, dots, rings or a line's stretches, each from its own `M`. */
export const drawn = (marks: Locator): number[] => marks.elements().map((path) => path.getAttribute('d')!.split('M').length - 1);

/** The hue each path of `marks` is painted in. */
export const fills = (marks: Locator): string[] => marks.elements().map((path) => (path as SVGPathElement).style.fill);

/** How strongly each of `marks` is drawn, a bar's part, or a hue's columns or dots in a series: 0.3 where its value is muted. */
export const strengths = (marks: Locator): number[] => marks.elements().map((mark) => Number(getComputedStyle(mark).opacity));
