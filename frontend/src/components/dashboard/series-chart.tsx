/**
 * A view in order or over time (F163.3; the mockup's `series.js`): the legend of its color, what
 * lies off the axis, and its plot, a panel per measure over one axis, at the card's width, down to
 * 320 px. The plot is laid out by `series-layout.ts` and painted by hand (`series-paint.ts`) into a
 * node rendered empty (F164.1); over each panel stands its measure's heading (`measure-heads.tsx`),
 * which sorts nothing, a series having no sort, its slot the panel with its heading, and beside it
 * what the panel says of itself (`series-words.ts`), cut to its room and whole in its tooltip. What
 * is drawn is the state's (`draw`, `series-draws.ts`), as is Relative: a change of either asks
 * nothing. Past the points and the dots the server answers a line under the chart says how many
 * there are. A view with nothing on its axis keeps its headings.
 */

import { Fragment, useLayoutEffect, useMemo, useRef } from 'react';
import { useChartBox } from '@/hooks/use-chart-box';
import type { Heads } from '@/hooks/use-measure-heads';
import { useViewWords } from '@/hooks/use-view-words';
import { figure, whole } from '@/lib/dashboard/figures';
import { legendOf } from '@/lib/dashboard/legend';
import { drawsOf } from '@/lib/dashboard/series-draws';
import { layOutSeries, type Series } from '@/lib/dashboard/series-layout';
import { dotsCut, panelWords } from '@/lib/dashboard/series-words';
import type { ViewState } from '@/lib/dashboard/state';
import { Legend } from './legend';
import { MeasureHead } from './measure-heads';
import { paintSeries } from './series-paint';

interface SeriesChartProps {
  series: Series;
  heads: Heads;
  draw: ViewState['draw'];
  relative: boolean;
}

export function SeriesChart({ series, heads, draw: { dots, cols, med, band }, relative }: SeriesChartProps) {
  const holder = useRef<HTMLDivElement>(null);
  const plot = useRef<SVGSVGElement>(null);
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
                ref={plot}
                width={layout.width}
                height={layout.height}
                className="chart serieschart"
                role="img"
                aria-label={`${heads.names.join(', ')} by ${series.by.label}`}
                data-testid="dashboard.series"
              />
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
    </>
  );
}
