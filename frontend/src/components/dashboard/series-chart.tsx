/**
 * A view in order or over time (F163.3; the mockup's `series.js`): the legend of its color, what
 * lies off the axis, and its plot, a panel per measure over one axis, at the card's width, down to
 * 320 px. The plot is laid out by `series-layout.ts` and painted by hand (`series-paint.ts`) into a
 * node rendered empty (F164.1); over each panel stands its measure's heading (`measure-heads.tsx`),
 * which sorts nothing, a series having no sort, its slot the panel with its heading, and beside it
 * what the panel says of itself (`series-words.ts`), cut to its room and whole in its tooltip. What
 * is drawn is the state's (`draw`, `series-draws.ts`), as is Relative: a change of either asks
 * nothing. Over the plot lies the surface the pointer is read on (`series-pointer.ts`,
 * `use-chart-pointer.ts`): the crosshair, the dot under it and its panel are drawn by hand too, and
 * a click there drills into the point, or into the item whose dot it is on. Past the points and the
 * dots the server answers a line under the chart says how many there are. A view with nothing on its
 * axis keeps its headings.
 */

import { Fragment, useLayoutEffect, useMemo, useRef, type MouseEvent } from 'react';
import { useChartBox } from '@/hooks/use-chart-box';
import { spotOf, useChartPointer } from '@/hooks/use-chart-pointer';
import type { SeriesDrill } from '@/hooks/use-drills';
import type { Heads } from '@/hooks/use-measure-heads';
import { useViewWords } from '@/hooks/use-view-words';
import { figure, whole } from '@/lib/dashboard/figures';
import { legendOf } from '@/lib/dashboard/legend';
import { drawsOf } from '@/lib/dashboard/series-draws';
import { layOutSeries, type Series } from '@/lib/dashboard/series-layout';
import { itemUnder, seriesCross, seriesTip, seriesUnder } from '@/lib/dashboard/series-pointer';
import { dotsCut, panelWords } from '@/lib/dashboard/series-words';
import type { ViewState } from '@/lib/dashboard/state';
import { Legend } from './legend';
import { MeasureHead } from './measure-heads';
import { paintCross } from './pointer-paint';
import { paintSeries } from './series-paint';

interface SeriesChartProps {
  series: Series;
  heads: Heads;
  draw: ViewState['draw'];
  relative: boolean;
  /** Where a click on a point, or on an item's dot, leads; none while the series drawn is not the view's. */
  drill: SeriesDrill | undefined;
}

export function SeriesChart({ series, heads, draw: { dots, cols, med, band }, relative, drill }: SeriesChartProps) {
  const holder = useRef<HTMLDivElement>(null);
  const plot = useRef<SVGGElement>(null);
  const cross = useRef<SVGGElement>(null);
  const { width, measure } = useChartBox(holder);
  const words = useViewWords();
  const { time } = words;
  const draws = useMemo(() => drawsOf(series, { dots, cols, med, band }), [series, dots, cols, med, band]);
  const layout = useMemo(
    () => (width > 0 && measure !== null ? layOutSeries(series, { width, measure, words: { time }, now: new Date(), draws, relative }) : null),
    [series, width, measure, time, draws, relative],
  );
  useLayoutEffect(() => {
    if (layout !== null && plot.current !== null) paintSeries(plot.current, layout);
  }, [layout]);
  const { off_axis: off, points } = series;
  const tip = useRef<HTMLDivElement>(null);
  const pointer = useChartPointer(tip, (at) => {
    if (cross.current === null || layout === null) return [];
    if (at === null) {
      paintCross(cross.current, []);
      return [];
    }
    const hit = seriesUnder(layout, points.length, at);
    paintCross(cross.current, seriesCross(layout, hit), hit.dot === null ? null : { ...hit.dot, radius: layout.panels[hit.dot.panel].radius });
    return seriesTip(series, hit, heads.names, words, drill !== undefined);
  });
  const press = (event: MouseEvent<SVGElement>) => {
    if (drill === undefined || layout === null) return;
    const hit = seriesUnder(layout, points.length, spotOf(event));
    const item = itemUnder(series, hit);
    if (item !== null && item.next === null) return;
    pointer.leave();
    if (item === null) drill.point(points[hit.point]);
    else drill.item(series.measures[hit.dot!.panel].grain!, item);
  };
  const said = points.length === 0 ? null : series.measures.map((_, j) => panelWords(series, j, draws, words));
  return (
    <>
      <Legend legend={legendOf(series, heads.names)} />
      {off !== null && (
        <p className="charttitle" title="What has no value here is no point on this axis" data-testid="dashboard.series.off">
          Off the axis: {off.label}, {figure(series.measures[0].format, off.values[0])}
        </p>
      )}
      <div ref={holder} className="series">
        {layout !== null && (
          <>
            {points.length > 0 ? (
              <svg
                width={layout.width}
                height={layout.height}
                className="chart serieschart"
                role="img"
                aria-label={`${heads.names.join(', ')} by ${series.by.label}`}
                data-testid="dashboard.series"
              >
                <g ref={plot} />
                <rect
                  x={layout.left}
                  y={layout.top}
                  width={layout.right - layout.left}
                  height={layout.bottom - layout.top}
                  className="surface"
                  onClick={press}
                  {...pointer.surface}
                  data-testid="dashboard.series.surface"
                />
                <g ref={cross} className="cross-layer" data-testid="dashboard.cross" />
              </svg>
            ) : (
              <div style={{ height: layout.height }} />
            )}
            {layout.panels.map((panel, j) => (
              <Fragment key={j}>
                <div className="dash-slot" style={{ left: layout.left, top: panel.slot.top, width: layout.right - layout.left, height: panel.slot.height }} data-slot={j} />
                <div className="dash-phead" style={{ left: layout.left, top: panel.headTop, width: layout.right - layout.left }}>
                  <MeasureHead heads={heads} j={j} />
                  {said !== null && (
                    <span className="said" title={said[j]} data-testid="dashboard.series.said">
                      {said[j]}
                    </span>
                  )}
                </div>
              </Fragment>
            ))}
          </>
        )}
      </div>
      {points.length === 0 && (
        <div className="empty" data-testid="dashboard.empty">
          {off === null ? 'Nothing in this scope' : 'Nothing on this axis'}
        </div>
      )}
      {series.total_points > points.length && (
        <div className="showall" data-testid="dashboard.series.cut">
          The latest {whole(points.length)} of {whole(series.total_points)} points
        </div>
      )}
      {dotsCut(series, heads.names).map((cut) => (
        <div key={cut} className="showall" data-testid="dashboard.series.dots-cut">
          {cut}
        </div>
      ))}
      <div ref={tip} className="dash-tip" hidden data-testid="dashboard.tip" />
    </>
  );
}
