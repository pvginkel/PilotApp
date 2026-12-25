/**
 * A series' plot painted by hand (F164.1): the marks of `series-layout.ts` put into the node
 * React renders empty and leaves alone, whole at each paint, and the focus's labels into one of their
 * own, over the surface the pointer is read on, so that they take a click. The headings over the plot
 * are the page's own elements, React's.
 */

import { DROPS } from '@/lib/dashboard/focus';
import { valueShown } from '@/lib/dashboard/palette';
import type { StripMarks } from '@/lib/dashboard/series-events';
import type { Fill, PanelMarks, SeriesLayout } from '@/lib/dashboard/series-layout';
import type { MarkerMark } from '@/lib/dashboard/series-markers';
import { line, node } from './svg-node';

/** A path of the class, where there is one to draw. */
const path = (d: string | null, className: string) => (d === null ? [] : [node('path', { d, class: className })]);

const paths = (fills: readonly Fill[], className: string) =>
  fills.map(({ fill, value, d }) => node('path', { d, class: className, style: value === null ? `fill:${fill}` : `fill:${fill};--shown:${valueShown(value)}` }));

/** The hatch the running quota week is drawn in. */
const HATCH = 'dash-hatch';

const hatch = () =>
  node(
    'defs',
    {},
    node('pattern', { id: HATCH, width: 7, height: 7, patternUnits: 'userSpaceOnUse', patternTransform: 'rotate(45)' }, line(0, 0, 0, 7, 'hatchline')),
  );

function panelNode(panel: PanelMarks, { left, right }: SeriesLayout): SVGElement {
  return node(
    'g',
    { class: 'spanel', 'data-testid': 'dashboard.series.panel' },
    ...panel.scale.flatMap(({ y, words }, index) => [
      line(left, right, y, y, index === 0 ? 'grid' : 'grid soft'),
      node('text', { x: left - 6, y: y + 4, class: 'ytick', 'text-anchor': 'end', 'data-testid': 'dashboard.series.scale' }, words),
    ]),
    ...path(panel.band, 'band'),
    ...path(panel.rolling, 'bandmed'),
    ...paths(panel.columns, 'column'),
    ...path(panel.line, 'pline'),
    ...paths(panel.dots, 'dot'),
    ...(panel.median === null
      ? []
      : [
          line(left, right, panel.median.y, panel.median.y, 'medline'),
          node('text', { x: right - 2, y: panel.median.y - 3, class: 'medlab', 'text-anchor': 'end', 'data-testid': 'dashboard.series.median' }, panel.median.words),
        ]),
    ...path(panel.rings, 'outring'),
    ...path(panel.focusRings, 'focusring'),
  );
}

/** The markers' dashed lines down to `bottom`, and over them all their labels, whose halo cuts them, each with what it marks in its tooltip. */
const markerNodes = (markers: readonly MarkerMark[], bottom: number) => [
  ...markers.map(({ x, top, shift }) => node('line', { x1: x, x2: x, y1: top, y2: bottom, class: shift ? 'marker shift' : 'marker', 'data-testid': 'dashboard.series.marker' })),
  ...markers.flatMap(({ label, shift, words }) =>
    label === null
      ? []
      : [
          node(
            'text',
            { x: label.x, y: label.y, class: shift ? 'markerlab shift' : 'markerlab', 'text-anchor': label.end ? 'end' : 'start', 'data-testid': 'dashboard.series.marker.label' },
            label.words,
            node('title', {}, words),
          ),
        ],
  ),
];

/** The events' strip: its name and its track, with the points' cells, an error's over the others, or why it holds none in its place. */
const stripNode = ({ top, height, baseline, others, errors, none }: StripMarks, { left, right }: SeriesLayout) =>
  node(
    'g',
    { class: 'evstrip', 'data-testid': 'dashboard.series.events' },
    node('text', { x: left - 6, y: baseline, class: 'evlab', 'text-anchor': 'end' }, 'Events'),
    ...(none === null
      ? [node('rect', { x: left, y: top, width: right - left, height, rx: 1, class: 'evtrack' }), ...path(others, 'evcell'), ...path(errors, 'evcell err')]
      : [node('text', { x: left, y: baseline, class: 'evlab', 'data-testid': 'dashboard.series.events.none' }, none)]),
  );

/** Paints `layout` into `plot`, in place of what it held. */
export function paintSeries(plot: SVGGElement, layout: SeriesLayout): void {
  const { left, right, top, bottom, foot, marked, running, markers, panels, strip, names, caption } = layout;
  plot.replaceChildren(
    hatch(),
    ...marked.map(({ x, width }) => node('rect', { x, y: top, width, height: bottom - top, class: 'markedcol' })),
    ...(running === null
      ? []
      : [
          node(
            'g',
            { class: 'curweek' },
            node('rect', { x: running.x, y: top, width: running.width, height: bottom - top, fill: `url(#${HATCH})`, 'data-testid': 'dashboard.series.running' }),
            node('text', { x: running.labelX, y: top - 18, class: 'curlab', 'data-testid': 'dashboard.series.running.words' }, running.words),
            node('title', {}, running.title),
          ),
        ]),
    ...panels.map((panel) => panelNode(panel, layout)),
    ...markerNodes(markers, bottom),
    line(left, right, bottom, bottom, 'axis'),
    ...(strip === null ? [] : [stripNode(strip, layout)]),
    ...names.flatMap(({ x, words, focus }) => [
      line(x, x, bottom, bottom + (foot > bottom ? 3 : 4), 'axis'),
      node('text', { x, y: foot + 16, class: focus ? 'xlab focus' : 'xlab', 'text-anchor': 'middle', 'data-testid': 'dashboard.series.name' }, words),
    ]),
    node('text', { x: right, y: foot + 32, class: 'xcap', 'text-anchor': 'end', 'data-testid': 'dashboard.series.caption' }, caption),
  );
}

/** Paints the focus's labels of `layout` into `labels`, in place of those it held: each a button that drops the focus, its press read on `labels`. */
export function paintFocus(labels: SVGGElement, { panels }: SeriesLayout): void {
  labels.replaceChildren(
    ...panels.flatMap((panel) =>
      panel.focusLabels.map(({ x, y, end, words }) =>
        node(
          'g',
          { class: 'focuslab', role: 'button', tabindex: 0 },
          node('title', {}, DROPS),
          node('text', { x, y, 'text-anchor': end ? 'end' : 'start', 'data-testid': 'dashboard.series.focus' }, words),
        ),
      ),
    ),
  );
}
