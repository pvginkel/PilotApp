/**
 * A series' plot painted by hand (F164.1): the marks of `series-layout.ts` put into the SVG node
 * React renders empty and leaves alone, whole at each paint. The headings over the plot are the
 * page's own elements, React's.
 */

import type { Fill, PanelMarks, SeriesLayout } from '@/lib/dashboard/series-layout';

const SVG = 'http://www.w3.org/2000/svg';

/** An SVG element with its attributes, and what it holds. */
function node(name: string, attributes: Record<string, string | number>, ...children: (SVGElement | string)[]): SVGElement {
  const element = document.createElementNS(SVG, name);
  for (const [key, value] of Object.entries(attributes)) element.setAttribute(key, String(value));
  element.append(...children);
  return element;
}

const line = (x1: number, x2: number, y1: number, y2: number, className: string) => node('line', { x1, x2, y1, y2, class: className });

/** A path of the class, where there is one to draw. */
const path = (d: string | null, className: string) => (d === null ? [] : [node('path', { d, class: className })]);

const paths = (fills: readonly Fill[], className: string) => fills.map(({ fill, d }) => node('path', { d, class: className, style: `fill:${fill}` }));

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
  );
}

/** Paints `layout` into `svg`, in place of what it held. */
export function paintSeries(svg: SVGSVGElement, layout: SeriesLayout): void {
  const { left, right, top, bottom, marked, running, panels, names, caption } = layout;
  svg.replaceChildren(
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
    line(left, right, bottom, bottom, 'axis'),
    ...names.flatMap(({ x, words }) => [
      line(x, x, bottom, bottom + 4, 'axis'),
      node('text', { x, y: bottom + 16, class: 'xlab', 'text-anchor': 'middle', 'data-testid': 'dashboard.series.name' }, words),
    ]),
    node('text', { x: right, y: bottom + 32, class: 'xcap', 'text-anchor': 'end', 'data-testid': 'dashboard.series.caption' }, caption),
  );
}
