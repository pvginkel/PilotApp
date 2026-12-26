/**
 * The view as it stands under its toolbar and its banner. `ViewFrame` is its boxes: the main area, which
 * scrolls, holding the view's scope and its card, the card its head over what the view draws; and at the
 * main area's right the drawer, while it is open. A table scrolls inside the card, the main area then
 * standing still at the room it has. `ViewChart` is what the view draws in the card: its answer as rows
 * (`rows-chart.tsx`), as a table (`rows-table.tsx`) or as a series (`series-chart.tsx`), under what the By
 * refuses of its measures.
 */

import type { ReactNode, Ref } from 'react';
import type { CallSelection } from '@/hooks/use-call-selection';
import type { ChartWindow } from '@/hooks/use-chart-window';
import type { DashboardView, Drawn } from '@/hooks/use-dashboard-view';
import type { DrawerMoves } from '@/hooks/use-drawer';
import type { Drills } from '@/hooks/use-drills';
import type { FocusMoves } from '@/hooks/use-focus';
import type { Heads } from '@/hooks/use-measure-heads';
import type { Words } from '@/lib/dashboard/describe';
import type { LabelOf } from '@/lib/dashboard/scope';
import type { SeriesEvents } from '@/lib/dashboard/series-events';
import type { ViewState } from '@/lib/dashboard/state';
import { cn } from '@/lib/utils';
import { Refused } from './measure-heads';
import { RowsChart } from './rows-chart';
import { RowsTable } from './rows-table';
import { SeriesChart } from './series-chart';

interface ViewFrameProps {
  /** A table is drawn, which scrolls inside the card. */
  table: boolean;
  /** What is drawn gives way to what is on its way. */
  changing: boolean;
  /** The main area is being filled: a line can still come over the card. */
  filling: boolean;
  /** The ref of the box around the main area and the drawer. */
  bodyRef: Ref<HTMLDivElement>;
  /** The ref of the main area, where it is what scrolls. */
  mainRef: Ref<HTMLDivElement>;
  scope: ReactNode;
  head: ReactNode;
  drawer: ReactNode;
  /** What the view draws. */
  children: ReactNode;
}

export function ViewFrame({ table, changing, filling, bodyRef, mainRef, scope, head, drawer, children }: ViewFrameProps) {
  return (
    <div ref={bodyRef} className="dash-body">
      <div ref={table ? undefined : mainRef} className={cn('dash-main', table && 'fit')} aria-busy={filling} data-testid="dashboard.main">
        {scope}
        <section className={changing ? 'dash-card changing' : 'dash-card'} aria-label="View" aria-busy={changing} data-testid="dashboard.card">
          {head}
          <div className="dash-chart">{children}</div>
        </section>
      </div>
      {drawer}
    </div>
  );
}

interface ViewChartProps {
  view: Pick<DashboardView, 'answer' | 'state' | 'relative' | 'zoom' | 'inPlace'>;
  drawn: Drawn;
  /** The headings of the answer; none before there is one. */
  heads: Heads | null;
  words: Words;
  label: LabelOf;
  events: SeriesEvents | null;
  chartWindow: ChartWindow;
  /** Takes a change of the view's look, in place of the entry. */
  onLook: (next: ViewState) => void;
  focus: FocusMoves;
  drills: Drills;
  /** Lists the items of a row, or of all; none before there is a state. */
  onItems: DrawerMoves['list'] | undefined;
  selection: CallSelection | null;
  /** The ref of the box a table scrolls in. */
  tableRef: Ref<HTMLDivElement>;
}

/** What the view draws under its card's head: its answer as a series, as a table or as rows, whose controls lead somewhere only while the answer is of the view at hand. */
export function ViewChart({ view, drawn, heads, words, label, events, chartWindow, onLook, focus, drills, onItems, selection, tableRef }: ViewChartProps) {
  const { answer, state, relative, zoom, inPlace } = view;
  const { series, rows, table } = drawn;
  if (heads === null) return <p className="empty">Loading the view…</p>;
  const inColor = state !== null && answer !== undefined && (answer.color?.key ?? null) === state.color;
  const light = inColor ? (lit: ViewState['lit']) => onLook({ ...state, lit }) : undefined;
  const ringed = inPlace ? focus : undefined;
  const listItems = inPlace ? onItems : undefined;
  return (
    <>
      <Refused heads={heads} words={words} />
      {series !== undefined && (
        <SeriesChart
          series={series}
          heads={heads}
          words={words}
          draw={heads.state.draw}
          markers={heads.state.markers}
          events={events}
          eventKinds={heads.state.events}
          relative={relative}
          onLit={light}
          focus={drawn.state!.focus === null ? null : label(drawn.state!.focus.dimension, drawn.state!.focus.key)}
          onDropFocus={ringed?.drop}
          zoom={zoom}
          chartWindow={chartWindow}
          drill={drills.series}
        />
      )}
      {rows !== undefined && (table ? <RowsTable rows={rows} heads={heads} words={words} onItems={listItems} scrollRef={tableRef} /> : <RowsChart rows={rows} heads={heads} words={words} relative={relative} onLit={light} onDrill={drills.rows} selection={selection} onItems={listItems} focus={ringed} />)}
    </>
  );
}
