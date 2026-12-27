/**
 * The window a view's series is drawn in (F164.5): the line its windows lie on (`series-window.ts`), and
 * the chart's window on it, which the gestures and the tools move (`use-chart-window.ts`). Each move is
 * written to the view, in place of its entry, and the windows before its zooms are kept for Undo, which
 * goes back over them one at a time (`window.ts`).
 */

import { useMemo } from 'react';
import { useChartWindow, type ChartWindow } from '@/hooks/use-chart-window';
import type { DashboardView } from '@/hooks/use-dashboard-view';
import type { Words } from '@/lib/dashboard/describe';
import type { Series } from '@/lib/dashboard/series-layout';
import { seriesLine } from '@/lib/dashboard/series-window';
import { placeKey, type ViewState } from '@/lib/dashboard/state';
import { stepped, stepsAt, undone, type Steps, type WindowLine } from '@/lib/dashboard/window';

/** The line the windows of `series` lie on; none for no series, and for one whose axis is no line. */
export function useSeriesLine(series: Series | undefined, { dimensions, time }: Words): WindowLine | null {
  return useMemo(() => (series === undefined ? null : seriesLine(series, { dimensions, time })), [series, dimensions, time]);
}

/** The window the view's series is drawn in, and Undo, with how many zooms it goes back over. */
interface Windowing {
  chartWindow: ChartWindow;
  zooms: number;
  undo: () => void;
}

/** The window of the view's series on its `line`, each move of it written to the view by `place` in place of the entry; `steps` the windows it had before its zooms, none before the first, and `onSteps` their keeping. */
export function useWindowing(
  steps: Steps | undefined,
  onSteps: (steps: Steps) => void,
  { state, zoom, inPlace }: Pick<DashboardView, 'state' | 'zoom' | 'inPlace'>,
  line: WindowLine | null,
  place: (next: ViewState, replace: boolean) => void,
): Windowing {
  const rezoom = (next: Steps) => {
    onSteps(next);
    place({ ...state!, zoom: next.zoom }, true);
  };
  const chartWindow = useChartWindow({ line, zoom, write: inPlace ? (to, zoomed) => rezoom(stepped(steps, state!, to, zoomed)) : null }, state === null ? '' : placeKey(state));
  const before = state === null ? [] : stepsAt(steps, state);
  return { chartWindow, zooms: before.length, undo: () => rezoom(undone(before, state!)) };
}
