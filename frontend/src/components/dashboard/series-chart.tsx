/**
 * A view in order or over time (F163.3; the mockup's `series.js`): the legend of its color, which
 * lights its values, what lies off the axis, and its plot, a panel per measure over one axis, at the
 * card's width, down to 320 px. The plot is laid out by `series-layout.ts` and painted by hand
 * (`series-paint.ts`) into a node rendered empty (F164.1); over each panel stands its measure's heading
 * (`measure-heads.tsx`), which sorts nothing, a series having no sort, its slot the panel with its
 * heading, and beside it what the panel says of itself (`series-words.ts`), cut to its room and whole
 * in its tooltip. What is drawn is the state's (`draw`, `series-draws.ts`), as is Relative: a change of
 * either asks nothing. Over the plot lies the surface the pointer is read on (`series-pointer.ts`,
 * `use-chart-pointer.ts`): the crosshair, the dot under it and its panel, which names the markers
 * there, are drawn by hand too, and a click there drills into the point, or into the item whose dot it
 * is on. The series is drawn in the view's window, a slice of the points loaded (`series-window.ts`),
 * which a drag or the wheel over the plot moves outside React (`use-chart-window.ts`): the plot is then
 * painted by hand in the window at hand, and the page takes the one the gesture ends in; the headings,
 * the legend and the lines under the chart stand meanwhile. On a line the strip of its points' events
 * stands under the axis (`series-events.ts`), drawn as they come, the series before them; where they
 * failed a line under the chart says so. The focus's labels stand over that surface, each a button that
 * drops it. Past the points and the dots the server answers a line there says how many there are. A
 * view with nothing on its axis keeps its headings.
 */

import { Fragment, useCallback, useEffect, useLayoutEffect, useMemo, useRef, type KeyboardEvent, type MouseEvent } from 'react';
import { useChartBox } from '@/hooks/use-chart-box';
import { spotOf, spotOn, useChartPointer } from '@/hooks/use-chart-pointer';
import type { ChartWindow } from '@/hooks/use-chart-window';
import type { SeriesDrill } from '@/hooks/use-drills';
import type { Heads } from '@/hooks/use-measure-heads';
import { useViewWords } from '@/hooks/use-view-words';
import { figure, whole } from '@/lib/dashboard/figures';
import { legendOf } from '@/lib/dashboard/legend';
import { drawsOf } from '@/lib/dashboard/series-draws';
import { eventLines, EVENTS_FAILED, type SeriesEvents } from '@/lib/dashboard/series-events';
import { layOutSeries, type Series, type SeriesLayout } from '@/lib/dashboard/series-layout';
import { itemUnder, markerLines, seriesCross, seriesTip, seriesUnder } from '@/lib/dashboard/series-pointer';
import { inWindow } from '@/lib/dashboard/series-window';
import { dotsCut, panelWords } from '@/lib/dashboard/series-words';
import type { ViewState } from '@/lib/dashboard/state';
import type { Zoom } from '@/lib/dashboard/window';
import { Legend } from './legend';
import { paintLit } from './lit-paint';
import { MeasureHead } from './measure-heads';
import { paintBrush, paintCross, paintTip } from './pointer-paint';
import { paintFocus, paintSeries } from './series-paint';

interface SeriesChartProps {
  series: Series;
  heads: Heads;
  draw: ViewState['draw'];
  /** The kinds of marker drawn. */
  markers: ViewState['markers'];
  /** The events of its points, none where its axis is no line; and the kinds of them chosen. */
  events: SeriesEvents | null;
  eventKinds: ViewState['events'];
  relative: boolean;
  /** Takes the color's values a press on the legend lights; none while the series drawn is not in the view's color. */
  onLit: ((lit: ViewState['lit']) => void) | undefined;
  /** The name of the focus it is opened on, none where there is none; and what drops it, none while the series drawn is not the view's. */
  focus: string | null;
  onDropFocus: (() => void) | undefined;
  /** The window it is drawn in, and what moves it. */
  zoom: Zoom;
  chartWindow: ChartWindow;
  /** Where a click on a point, or on an item's dot, leads; none while the series drawn is not the view's. */
  drill: SeriesDrill | undefined;
}

/** What the plot holds: the points in view, laid out. */
interface Drawn {
  view: Series;
  layout: SeriesLayout;
}

export function SeriesChart({ series, heads, draw: { dots, cols, med, band }, markers, events, eventKinds, relative, onLit, focus, onDropFocus, zoom, chartWindow, drill }: SeriesChartProps) {
  const holder = useRef<HTMLDivElement>(null);
  const plot = useRef<SVGGElement>(null);
  const brush = useRef<SVGGElement>(null);
  const cross = useRef<SVGGElement>(null);
  const focusLabels = useRef<SVGGElement>(null);
  const { width, measure } = useChartBox(holder);
  const words = useViewWords();
  const { dimensions, time } = words;
  // The series in a window: the points it holds, what is drawn of them, and their layout, none before the chart's box is measured.
  const drawIn = useCallback(
    (at: Zoom) => {
      const view = inWindow(series, at);
      const draws = drawsOf(view, { dots, cols, med, band });
      const given = { events, draws, markers, eventKinds, relative, focus };
      return { view, draws, layout: width > 0 && measure !== null ? layOutSeries(view, { width, measure, words: { dimensions, time }, now: new Date(), ...given }) : null };
    },
    [series, width, measure, dimensions, time, dots, cols, med, band, markers, events, eventKinds, relative, focus],
  );
  const { view, draws, layout } = useMemo(() => drawIn(zoom), [drawIn, zoom]);
  const { off_axis: off } = series;
  const { points } = view;

  // On the plot now: the page's own drawing, or a gesture's while it moves the window.
  const drawn = useRef<Drawn | null>(null);
  const tip = useRef<HTMLDivElement>(null);
  const pointer = useChartPointer(tip, (at) => {
    if (cross.current === null || drawn.current === null) return [];
    if (at === null) {
      paintCross(cross.current, []);
      return [];
    }
    const { view, layout } = drawn.current;
    const hit = seriesUnder(layout, view.points.length, at);
    paintCross(cross.current, seriesCross(layout, hit), hit.dot === null ? null : { ...hit.dot, radius: layout.panels[hit.dot.panel].radius });
    const held = eventLines(events, view.points[hit.point], eventKinds);
    return [...seriesTip(view, hit, heads.names, words, held, drill !== undefined), ...markerLines(layout, hit)];
  });
  useLayoutEffect(() => {
    if (layout === null || points.length === 0) {
      chartWindow.plotted(null);
      return;
    }
    const { left, right, top, bottom } = layout;
    const paint = ({ view, layout }: { view: Series; layout: SeriesLayout | null }) => {
      if (layout === null || plot.current === null || focusLabels.current === null) return;
      drawn.current = { view, layout };
      paintSeries(plot.current, layout);
      paintFocus(focusLabels.current, layout);
      pointer.stays();
    };
    chartWindow.plotted({
      left,
      right,
      spot: (client) => spotOn(plot.current!, client),
      draw: (at) => paint(drawIn(at)),
      redraw: () => paint({ view, layout }),
      brush: (area) => {
        if (brush.current === null || tip.current === null) return;
        pointer.leave();
        paintBrush(brush.current, area === null ? null : { ...area, top, bottom });
        paintTip(tip.current, area === null ? [] : area.lines, area === null ? null : area.client);
      },
    });
  });
  useLayoutEffect(() => chartWindow.laidOut(), [chartWindow, layout]);
  useLayoutEffect(() => () => chartWindow.plotted(null), [chartWindow]);
  useEffect(() => chartWindow.over(holder.current!), [chartWindow]);
  const press = (event: MouseEvent<SVGElement>) => {
    if (drill === undefined || drawn.current === null) return;
    const { view, layout } = drawn.current;
    const hit = seriesUnder(layout, view.points.length, spotOf(event));
    const item = itemUnder(view, hit);
    if (item !== null && item.next === null) return;
    pointer.leave();
    if (item === null) drill.point(view.points[hit.point]);
    else drill.item(view.measures[hit.dot!.panel].grain!, item);
  };
  const pressFocus = (event: MouseEvent | KeyboardEvent) => {
    event.preventDefault();
    onDropFocus?.();
  };
  const legend = legendOf(series, heads.names);
  const said = points.length === 0 ? null : view.measures.map((_, j) => panelWords(view, j, draws, words));
  return (
    <>
      {legend !== null && <Legend legend={legend} lit={heads.state.lit} onLit={onLit} show={(values, lit) => paintLit(holder.current!, values, lit)} />}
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
                aria-busy={events === 'waiting'}
                onContextMenu={chartWindow.menu}
                data-testid="dashboard.series"
              >
                <g ref={plot} />
                <g ref={brush} />
                <rect
                  x={layout.left}
                  y={layout.top}
                  width={layout.right - layout.left}
                  height={layout.foot - layout.top}
                  className="surface"
                  onClick={press}
                  onPointerDown={chartWindow.press}
                  {...pointer.surface}
                  data-testid="dashboard.series.surface"
                />
                <g ref={cross} className="cross-layer" data-testid="dashboard.cross" />
                <g ref={focusLabels} onClick={pressFocus} onKeyDown={(event) => (event.key === 'Enter' || event.key === ' ') && pressFocus(event)} />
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
      {events === 'failed' && (
        <div className="showall" data-testid="dashboard.series.events-failed">
          {EVENTS_FAILED}
        </div>
      )}
      {series.total_points > series.points.length && (
        <div className="showall" data-testid="dashboard.series.cut">
          The latest {whole(series.points.length)} of {whole(series.total_points)} points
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
