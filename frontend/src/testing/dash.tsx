/** The dashboard's screen around what a test draws of it, which the styles are keyed on: `Dash`, a view's own boxes (view-card.tsx), its main area over its card and its chart; `ViewOn`, a view in them on the answer it draws; `HeadedView`, one whose headings work; and `InDash`, the screen alone. */

import { useState, type ComponentProps, type ReactNode } from 'react';
import { vi } from 'vitest';
import { DragLayer } from '@/components/dashboard/measure-heads';
import { ViewChart, ViewFrame } from '@/components/dashboard/view-card';
import { useChartWindow } from '@/hooks/use-chart-window';
import { drawnBy } from '@/hooks/use-dashboard-view';
import { useMeasureHeads, type Heads } from '@/hooks/use-measure-heads';
import type { Answer } from '@/lib/dashboard/queries';
import { settle } from '@/lib/dashboard/sorts';
import { readState, writeState, type ViewState } from '@/lib/dashboard/state';
import { headsOf, WORDS } from './dashboard';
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

/** `children` in the chart's box; what else the frame takes, a table's look, the card's head or the drawer, where the test gives it. */
export function Dash({ children, ...frame }: Pick<Frame, 'children'> & Partial<Frame>) {
  return (
    <InDash>
      <ViewFrame table={false} changing={false} filling={false} bodyRef={null} mainRef={null} scope={null} head={null} drawer={null} {...frame}>
        {children}
      </ViewFrame>
    </InDash>
  );
}

type Chart = ComponentProps<typeof ViewChart>;

interface ViewOnProps extends Partial<Frame>, Partial<Pick<Chart, 'words' | 'focus' | 'heads'>> {
  state: ViewState;
  /** The answer it draws, the state's; none before the first. */
  answer?: Answer;
}

/** The view at `state` in its card, on `answer`, under the card's head where the test gives one; what a press on what it draws leads to is nothing, unless given. */
export function ViewOn({ state, answer, words = WORDS, focus = { open: vi.fn(), drop: vi.fn(), opening: false }, heads = answer === undefined ? null : headsOf(answer), ...frame }: ViewOnProps) {
  const view = { state, answer, table: state.presentation === 'table', relative: state.relative, inPlace: true, zoom: state.zoom };
  const drawn = drawnBy(view);
  const chartWindow = useChartWindow({ line: null, zoom: null, write: null }, '');
  return (
    <Dash table={drawn.table} {...frame}>
      <ViewChart
        view={view}
        drawn={drawn}
        heads={heads}
        words={words}
        label={(_, value) => value ?? ''}
        events={null}
        chartWindow={chartWindow}
        onLook={vi.fn()}
        focus={focus}
        drills={{ rows: undefined, series: undefined }}
        onItems={vi.fn()}
        selection={null}
        tableRef={null}
      />
    </Dash>
  );
}

/** The view moved to `state`, a new entry, or the entry in place where `replace`. */
type Place = (state: ViewState, replace?: boolean) => void;

const NoPanel: Heads['panel'] = () => null;

interface HeadedViewProps extends Pick<ViewOnProps, 'words'> {
  /** The state it opens on, as an address carries it. */
  from: string;
  /** The answer it draws at a state. */
  answer: (state: ViewState) => Answer;
  /** Told each move: the state as an address carries it, and whether it replaces the entry. */
  onState?: (state: string, replace: boolean) => void;
  /** What a heading's menu's sign opens; none, nothing. */
  panel?: Heads['panel'];
  /** The card's head, on the view's state and its moves. */
  head?: (state: ViewState, place: Place) => ReactNode;
}

/** A view whose headings sort, change, move and remove its measures: it holds its state as the screen does, a sort following its column, and the shell's keys are there. */
export function HeadedView({ from, answer: answerAt, onState, panel = NoPanel, head, words = WORDS }: HeadedViewProps) {
  const [state, setState] = useState(() => readState(from));
  const answer = answerAt(state);
  const place: Place = (next, replace = false) => {
    const settled = settle({ sorts: {}, opened: null }, state, next, words.dimensions).state;
    onState?.(writeState(settled), replace);
    setState(settled);
  };
  const heads = useMeasureHeads(state, answer, place, words)!;
  return (
    <>
      <ShellKeys />
      {/* The drag's layer has no box of its own, and stands anywhere in the screen. */}
      <ViewOn state={state} answer={answer} words={words} heads={{ ...heads, panel }} head={head?.(state, place)} drawer={<DragLayer layer={heads.layer} />} />
    </>
  );
}
