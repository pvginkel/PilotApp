/**
 * The dashboard's screen around what a test draws of it, which the styles are keyed on: `Dash`, a
 * view's own boxes (view-card.tsx), its main area over its card and its chart; `ViewOn`, a view in
 * them on the answer it draws, a series in its window; `HeadedView`, one that holds its state, its
 * headings working; and `InDash`, the screen alone.
 */

import { useMemo, useState, type ComponentProps, type ReactNode } from 'react';
import { CardHeadFrame } from '@/components/dashboard/card-head';
import { DragLayer } from '@/components/dashboard/measure-heads';
import { SeriesOptions } from '@/components/dashboard/series-options';
import { ViewChart, ViewFrame } from '@/components/dashboard/view-card';
import { WindowTools } from '@/components/dashboard/window-tools';
import { drawnBy } from '@/hooks/use-dashboard-view';
import { useMeasureHeads, type Heads } from '@/hooks/use-measure-heads';
import { useSeriesLine, useWindowing } from '@/hooks/use-windowing';
import type { Answer } from '@/lib/dashboard/queries';
import { settle } from '@/lib/dashboard/sorts';
import { answerKey, isSeries, readState, writeState, type ViewState } from '@/lib/dashboard/state';
import { windowed, type Steps } from '@/lib/dashboard/window';
import { headsOf } from './dashboard';
import { WORDS } from './dashboard-series';
import { ShellKeys } from './shell-keys';
import '@/components/dashboard/dashboard.css';

type Frame = ComponentProps<typeof ViewFrame>;

/** The screen in the window it fills, with `children` in it, one under the other: the new tab's panel, the line of tabs, or what the toolbar or its panes hold. */
export function InDash({ children }: { children: ReactNode }) {
  return (
    <div className="h-window flex flex-col">
      <div className="screen-stack">
        <section className="dash">{children}</section>
      </div>
    </div>
  );
}

/** A view's boxes with nothing in them, standing still. */
const EMPTY: Omit<Frame, 'children'> = { table: false, changing: false, filling: false, bodyRef: null, mainRef: null, scope: null, head: null, drawer: null };

/** `children` in the chart's box; what else the frame takes, a table's look, the card's head or the drawer, where the test gives it. */
export function Dash({ children, ...frame }: Pick<Frame, 'children'> & Partial<Frame>) {
  return (
    <InDash>
      <ViewFrame {...EMPTY} {...frame}>
        {children}
      </ViewFrame>
    </InDash>
  );
}

type Chart = ComponentProps<typeof ViewChart>;

/** The view moved to `state`, a new entry, or the entry in place where `replace`. */
type Place = (state: ViewState, replace?: boolean) => void;

const nothing = () => undefined;
const NO_FOCUS: Chart['focus'] = { open: nothing, drop: nothing, opening: false };
const NO_DRILLS: Chart['drills'] = { rows: undefined, series: undefined };

interface ViewOnProps extends Partial<Omit<Frame, 'children'>>, Partial<Pick<Chart, 'words' | 'label' | 'heads' | 'events' | 'onLook' | 'focus' | 'drills' | 'onItems' | 'selection'>> {
  state: ViewState;
  /** The answer it draws, the state's; none before the first. */
  answer?: Answer;
  /** Told where the view is moved to: by its window, by the legend, unless `onLook` takes that, and by its card's head. */
  onState?: Place;
  /** Its card's head is there as the screen has it, with the window's tools and Options in it; + Measure, By's list and Color's draw nothing. Else what `head` gives. */
  cardHead?: boolean;
}

/** The view at `state` in its card, on `answer`, the headings over it doing nothing; what a press on what it draws leads to is nothing, unless given. A series on a line is in the state's window, which moves by what `onState` is told. */
export function ViewOn({
  state,
  answer,
  words = WORDS,
  label = (_, value) => value ?? '',
  heads = answer === undefined ? null : headsOf(answer, { state }),
  events = null,
  onState = nothing,
  onLook = (next) => onState(next, true),
  focus = NO_FOCUS,
  drills = NO_DRILLS,
  onItems = nothing,
  selection = null,
  cardHead = false,
  head = null,
  ...frame
}: ViewOnProps) {
  const view = { state, answer, table: state.presentation === 'table', relative: state.relative, inPlace: true, zoom: state.zoom };
  const drawn = drawnBy(view);
  const { series, rows, table } = drawn;
  const [steps, setSteps] = useState<Steps | undefined>(undefined);
  const line = useSeriesLine(series, words);
  const { chartWindow, zooms, undo } = useWindowing(steps, setSteps, view, line, onState);
  const toolbar = (
    <CardHeadFrame
      state={state}
      rows={rows}
      words={words}
      tools={line !== null && <WindowTools window={chartWindow} whole={line.wholeWords} steps={zooms} onUndo={undo} />}
      options={isSeries(state) && series !== undefined ? <SeriesOptions state={state} series={series} zoom={view.zoom} events={events} words={words} onState={(next) => onState(next, true)} /> : null}
      addMeasure={null}
      byPanel={() => null}
      colorPanel={() => null}
      onItems={nothing}
      onState={onState}
    />
  );
  return (
    <InDash>
      <ViewFrame {...EMPTY} table={table} {...frame} head={cardHead ? toolbar : head}>
        <ViewChart
          view={view}
          drawn={drawn}
          heads={heads}
          words={words}
          label={label}
          events={events}
          chartWindow={chartWindow}
          onLook={onLook}
          focus={focus}
          drills={drills}
          onItems={onItems}
          selection={selection}
          tableRef={null}
        />
      </ViewFrame>
      {heads !== null && <DragLayer layer={heads.layer} />}
    </InDash>
  );
}

const NoPanel: Heads['panel'] = () => null;

interface HeadedViewProps extends Omit<ViewOnProps, 'state' | 'answer' | 'heads' | 'head' | 'onState' | 'onLook'> {
  /** The state it opens on, as an address carries it. */
  from: string;
  /** The answer of a state, asked again where the state is of another answer, as the screen reads it, or where this is another function: the walk's event. */
  answer: (state: ViewState) => Answer;
  /** Told each move: the state as an address carries it, and whether it replaces the entry. */
  onState?: (state: string, replace: boolean) => void;
  /** What a heading's menu's sign opens; none, nothing. */
  panel?: Heads['panel'];
  /** The card's head, on the view's state and its moves. */
  head?: (state: ViewState, place: Place) => ReactNode;
}

/** A view that holds its state as the screen does, moved by its headings, its legend, its window and its card's head: a sort follows its column, the window goes with the place it lies in, and the shell's keys are there. */
export function HeadedView({ from, answer: answerAt, onState, panel = NoPanel, head, words = WORDS, ...view }: HeadedViewProps) {
  const [state, setState] = useState(() => readState(from));
  const key = answerKey(state);
  const answer = useMemo(() => answerAt(readState(key)), [answerAt, key]);
  const place: Place = (next, replace = false) => {
    const moved = windowed(state, settle({ sorts: {}, opened: null }, state, next, words.dimensions).state);
    onState?.(writeState(moved), replace);
    setState(moved);
  };
  const heads = useMeasureHeads(state, answer, place, words)!;
  return (
    <>
      <ShellKeys />
      <ViewOn {...view} state={state} answer={answer} words={words} heads={{ ...heads, panel }} head={head?.(state, place)} onState={place} />
    </>
  );
}
