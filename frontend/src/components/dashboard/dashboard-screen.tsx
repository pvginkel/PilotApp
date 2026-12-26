/**
 * The dashboard's screen (F160), a module of its own, which the shell loads at the dashboard's
 * first opening (F160.2): a page that never opens it never loads it. Out of sight it lies under
 * the Projects screen, in its box, out of the flow, its visibility off and inert, and what lies
 * under it is out of view (`ScreenInView`); it keeps its scroll and its answers, and reads again
 * on the walk's event whichever screen shows (`use-walk-reads.ts`).
 *
 * Top to bottom (the mockup's `frame.js`): the line of view tabs, while more than one is open
 * (`view-tabs.tsx`); then the tab at hand: on the new tab's panel (`views-panel.tsx`), or its view, the
 * global toolbar, with one view its tab at the toolbar's left and copy-plus at its end; the banner, what
 * failed; the main area, which scrolls, holding the view's scope (`scope.tsx`) and its card: its head, the
 * view's toolbar (`card-head.tsx`), then the view as rows, a row of which drills into its value
 * (`use-drills.ts`), as a table (`rows-table.tsx`), which scrolls inside the card, the main area then
 * standing still at the room it has, or in order or over time as a series (`series-chart.tsx`), whose points
 * and items drill too; in each the measures are the columns, a series' panels, each changed in its heading
 * (`measure-heads.tsx`). A series on a line is drawn in the view's window, its tools in the card's head
 * (`window-tools.tsx`, `use-chart-window.ts`), and what a series draws is chosen in Options there
 * (`series-options.tsx`); its events are a read of their own, asked once it stands (`use-series-events.ts`).
 * The legend of the rows and of a series lights the color's values, and the focus's ring on them drops it,
 * or opens the view on another thing (`use-focus.ts`). At the main area's right stands the drawer, once
 * opened from a row, from All or from the head, the items behind it a list (`items-drawer.tsx`), or a
 * conversation in its reader, from an item, from a row by Call or from a Call's dot in a series
 * (`reader.tsx`, `use-call-reads.ts`); the call selected there is one for the reader and the chart,
 * whichever it was pressed in (`use-call-selection.ts`). Each move of the view keeps the sorts the tab
 * remembers by By (`sorts.ts`), the state the tab opened with read for the first of them, and lets the
 * window go with the place it lay in (`window.ts`); one that changes the view's look alone asks nothing. The
 * tabs follow the address (`use-view-tabs.ts`), read off the hash as the browser holds it; `#dash` names
 * none and shows the tab at hand as it was left, the panel at the first opening. The toolbar's left holds
 * the view's time after the one view's tab (`time-picker.tsx`), its right Reset and Save view, and no
 * Refresh (F160.7): the screen reads again by itself. The parts of the catalogue that the tab at hand is
 * worded from are read here, once for its view or for its panel, and handed down as `words`
 * (`use-view-words.ts`).
 *
 * Each tab's answers are kept for as long as the tab (F160.6), By's counts among them: a tab out of
 * sight holds its view's queries without reading them, so that the walk's event leaves them stale
 * and they are read again as the tab is brought into view. By's counts under way are the screen's,
 * each followed over the stream until it ends or no tab stands in its scope (`by-counts.ts`). Where
 * a tab's main area, its table and its drawer were scrolled to is kept with it in the browser, each its
 * own (`use-kept-scroll.ts`). The windows its zooms left, which Undo goes back over, are the page's alone,
 * kept for as long as the tab is open; and so is the sort of the drawer's lists, one for every tab.
 */

import { useCallback, useMemo, useState, useSyncExternalStore } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useSseContext } from '@/contexts/sse-context';
import { ByCounts, useByCountTasks, useCountFollowed } from '@/hooks/use-by-counts';
import { useCallReads } from '@/hooks/use-call-reads';
import { useCallSelection, type CallSelection, type SelectedFrom } from '@/hooks/use-call-selection';
import { useChartWindow, type ChartWindow } from '@/hooks/use-chart-window';
import { ReadFailures, shapeOf, useDashboardView, type Failure } from '@/hooks/use-dashboard-view';
import { useDrawer, type DrawerMoves } from '@/hooks/use-drawer';
import { useDrills } from '@/hooks/use-drills';
import { useFocus, type FocusMoves } from '@/hooks/use-focus';
import { useKeptScroll, type KeptBox } from '@/hooks/use-kept-scroll';
import { useMeasureHeads, type Heads } from '@/hooks/use-measure-heads';
import { useHeldTexts } from '@/hooks/use-reader-texts';
import { ScreenInView } from '@/hooks/use-screens';
import { useSeriesEvents } from '@/hooks/use-series-events';
import { useViewTabMoves, useViewTabs, useViewTabsAt, type ViewTab } from '@/hooks/use-view-tabs';
import { useValueLabels } from '@/hooks/use-value-labels';
import { useViewWords, useWordsAgain } from '@/hooks/use-view-words';
import { WriteFailures } from '@/hooks/use-view-writes';
import { useWalkReads } from '@/hooks/use-walk-reads';
import { byCountsQuery, type ByCountTasks, type Count } from '@/lib/dashboard/by-counts';
import type { Words } from '@/lib/dashboard/describe';
import { itemLeft, UNSORTED, type ItemSorts } from '@/lib/dashboard/items';
import { addressQuery, answerQuery, callsQuery, eventsQuery, itemsQuery, knowNormal, quickFilterCountsQuery, stateOf } from '@/lib/dashboard/queries';
import { readIn } from '@/lib/dashboard/reader';
import type { Rows } from '@/lib/dashboard/rows-layout';
import { drawerNamed, focusNamed, valuesNamed, type LabelOf } from '@/lib/dashboard/scope';
import type { SeriesEvents } from '@/lib/dashboard/series-events';
import type { Series } from '@/lib/dashboard/series-layout';
import { seriesLine } from '@/lib/dashboard/series-window';
import { settle } from '@/lib/dashboard/sorts';
import { answerKey, countsKey, eventsKey, formKey, isSeries, itemsKey, placeKey, readState, scopeKey, writeState, type ViewState } from '@/lib/dashboard/state';
import { stepped, stepsAt, undone, windowed, type Steps, type WindowLine } from '@/lib/dashboard/window';
import { cn } from '@/lib/utils';
import { Banner, type Wrote } from './banner';
import { CardHead } from './card-head';
import { ItemsDrawer } from './items-drawer';
import { DragLayer, Refused } from './measure-heads';
import { RowsChart } from './rows-chart';
import { RowsTable } from './rows-table';
import { ResetButton, SaveViewButton } from './save-view';
import { Scope } from './scope';
import { SeriesChart } from './series-chart';
import { SeriesOptions } from './series-options';
import { TimePicker } from './time-picker';
import { NewViewButton, OneTab, ViewTabLine } from './view-tabs';
import { ViewsPanel } from './views-panel';
import { WindowTools } from './window-tools';
import './dashboard.css';

export function DashboardScreen({ shown }: { shown: boolean }) {
  useWalkReads();
  const byCounts = useByCountTasks();
  const counting = useSyncExternalStore(byCounts.subscribe, byCounts.underWay);
  useViewTabsAt(shown);
  const { tabs, at } = useViewTabs();
  const moves = useViewTabMoves();
  // Each open tab's windows before its zooms: a tab closed and opened again by Back has none.
  const [zooms, setZooms] = useState<Readonly<Record<string, Steps>>>({});
  const ofOpen = Object.entries(zooms).filter(([id]) => tabs.some((tab) => tab.id === id));
  if (ofOpen.length < Object.keys(zooms).length) setZooms(Object.fromEntries(ofOpen));
  const [itemSorts, setItemSorts] = useState<ItemSorts>(UNSORTED);
  // A write's failure, until its banner is closed.
  const [failed, setFailed] = useState<Failure | null>(null);
  const wrote = { failure: failed, close: () => setFailed(null) };
  // The reads of the tab at hand apart from its answer that stand failed, by their readers.
  const [reads, setReads] = useState<ReadonlyMap<string, Failure>>(new Map());
  const stand = useCallback(
    (reader: string, failure: Failure | null) =>
      setReads((was) => {
        if (failure === null ? !was.has(reader) : was.get(reader) === failure) return was;
        const next = new Map(was);
        if (failure === null) next.delete(reader);
        else next.set(reader, failure);
        return next;
      }),
    [],
  );
  return (
    <ScreenInView value={shown}>
      <section className={shown ? 'dash' : 'dash away'} inert={!shown} aria-label="Dashboard" data-testid="dashboard">
        {/* eslint-disable-next-line no-restricted-properties -- a real timestamp: when the write failed, set against a read's errorUpdatedAt */}
        <WriteFailures.Provider value={(error) => setFailed({ error, at: Date.now() })}>
          <ReadFailures.Provider value={stand}>
            <ByCounts.Provider value={byCounts}>
              {at !== null && (
                <>
                  {tabs.length > 1 && <ViewTabLine tabs={tabs} at={at} moves={moves} />}
                  {at.now === null ? (
                    <NewTab key={at.id} tab={at} moves={moves} wrote={wrote} />
                  ) : (
                    <View
                      key={at.id}
                      tab={at}
                      now={at.now}
                      one={tabs.length === 1}
                      moves={moves}
                      wrote={wrote}
                      reads={[...reads.values()]}
                      steps={zooms[at.id]}
                      onSteps={(steps) => setZooms((was) => ({ ...was, [at.id]: steps }))}
                      itemSorts={itemSorts}
                      onItemSorts={setItemSorts}
                    />
                  )}
                  {tabs.map((tab) => tab !== at && tab.now !== null && <KeptView key={tab.id} now={tab.now} />)}
                </>
              )}
              {counting.map((count) => (
                <FollowedCount key={count.serial} tasks={byCounts} count={count} />
              ))}
            </ByCounts.Provider>
          </ReadFailures.Provider>
        </WriteFailures.Provider>
      </section>
    </ScreenInView>
  );
}

interface ViewProps {
  tab: ViewTab;
  now: string;
  /** It is the one view: its tab stands at the toolbar's left, copy-plus at its end. */
  one: boolean;
  moves: ReturnType<typeof useViewTabMoves>;
  wrote: Wrote;
  /** The reads of its scope that stand failed. */
  reads: readonly Failure[];
  /** The windows it had before its zooms, none before the first, and their keeping. */
  steps: Steps | undefined;
  onSteps: (steps: Steps) => void;
  /** The sorts of the drawer's lists, and their keeping. */
  itemSorts: ItemSorts;
  onItemSorts: (sorts: ItemSorts) => void;
}

/** The new tab's panel, on the catalogue's words as it reads them. */
function NewTab({ tab, moves, wrote }: Pick<ViewProps, 'tab' | 'moves' | 'wrote'>) {
  return <ViewsPanel tab={tab} moves={moves} words={useViewWords()} wrote={wrote} />;
}

/** The catalogue read again where it was refused, as what it stands beside comes to be drawn, which takes its words from its props. */
function WordsAgain() {
  useWordsAgain();
  return null;
}

type DashboardView = ReturnType<typeof useDashboardView>;

/** The answer drawn: a series, or rows, and those as a table or not; and the state it is of. */
interface Drawn {
  series: Series | undefined;
  rows: Rows | undefined;
  table: boolean;
  state: ViewState | null;
}

/** What the view draws. */
function drawnBy({ answer, table }: DashboardView): Drawn {
  if (answer === undefined) return { series: undefined, rows: undefined, table, state: null };
  const series = 'points' in answer ? answer : undefined;
  return { series, rows: 'rows' in answer ? answer : undefined, table: table && series === undefined, state: readState(stateOf(answer.address)) };
}

/** The window of time of the view's answer, which is of the state `drawn`, where that is of the time shown. */
const windowIn = ({ answer, state }: DashboardView, drawn: ViewState | null) => (drawn !== null && state !== null && JSON.stringify(drawn.time) === JSON.stringify(state.time) ? answer!.window : undefined);

/** The values the view at `state` names, and the focus of the state `drawn`, which is named until the next one is. */
const namedIn = (state: ViewState | null, drawn: ViewState | null) => [...(state === null ? [] : [...valuesNamed(state), ...drawerNamed(state)]), ...(drawn === null ? [] : focusNamed(drawn))];

/** What the drawer of the view at `state` shows, for its scroll: a conversation, a list, or null while it is closed; undefined until there is a state. */
function drawerShows(state: ViewState | null): string | null | undefined {
  if (state === null) return undefined;
  const conversation = readIn(state);
  if (conversation !== null) return `conversation ${conversation}`;
  return state.drawer ? itemsKey(state) : null;
}

/** The list that the conversation read at `state` was opened from, by its key; '' where none is read. */
const listLeft = (state: ViewState | null) => (state === null || readIn(state) === null ? '' : itemsKey(itemLeft(state)));

/** Whether the quick filters' counts of the view at `state` are still to come, which can add a line over the card: the main area is then being filled (`use-kept-scroll.ts`). */
function useCountsPending(state: ViewState | null): boolean {
  const { addEventListener, isConnected, requestId } = useSseContext();
  return useQuery({ ...quickFilterCountsQuery(state === null ? '' : countsKey(state), addEventListener, isConnected ? requestId : null), enabled: false }).isPending;
}

interface ViewMoves {
  /** The state a move to `next` comes to, on the sort the tab remembers there, with the sorts it remembers then. */
  settling: (next: ViewState) => ReturnType<typeof settle>;
  /** Moves the view to `next`, a new entry, or the entry in place where `replace`. */
  place: (next: ViewState, replace?: boolean) => void;
}

/** The moves of the view of `tab`, at `state`. */
function usePlaced({ tab, moves, onSteps }: ViewProps, state: ViewState | null, { dimensions }: Words): ViewMoves {
  const queryClient = useQueryClient();
  const openedRead = useQuery({ ...addressQuery(queryClient, tab.opened ?? ''), enabled: tab.opened !== null });
  const opened = openedRead.data === undefined ? null : readState(stateOf(openedRead.data.address));
  const settling = (next: ViewState) => settle({ sorts: tab.sorts, opened }, state!, next, dimensions);
  const place = (next: ViewState, replace = false) => {
    const settled = settling(next);
    const moved = windowed(state!, settled.state);
    if (placeKey(moved) !== placeKey(state!)) onSteps({ place: placeKey(moved), zoom: null, before: [] });
    const written = writeState(moved);
    // A change of the look, of the band's length or of the drawer's row alone leaves a normal form: the page asks the server for none.
    if (formKey(moved) === formKey(state!)) knowNormal(queryClient, written);
    moves.set(tab.id, written, replace, settled.sorts);
  };
  return { settling, place };
}

/** The line the windows of `series` lie on; none for no series, and for one whose axis is no line. */
function useSeriesLine(series: Series | undefined, { dimensions, time }: Words): WindowLine | null {
  return useMemo(() => (series === undefined ? null : seriesLine(series, { dimensions, time })), [series, dimensions, time]);
}

/** The window the view's series is drawn in, and Undo, with how many zooms it goes back over. */
interface Windowing {
  chartWindow: ChartWindow;
  zooms: number;
  undo: () => void;
}

/** The window of the view's series on its `line`, each move of it written to the view by `place` in place of the entry. */
function useWindowing({ steps, onSteps }: ViewProps, { state, zoom, inPlace }: DashboardView, line: WindowLine | null, place: ViewMoves['place']): Windowing {
  const rezoom = (next: Steps) => {
    onSteps(next);
    place({ ...state!, zoom: next.zoom }, true);
  };
  const chartWindow = useChartWindow({ line, zoom, write: inPlace ? (to, zoomed) => rezoom(stepped(steps, state!, to, zoomed)) : null }, state === null ? '' : placeKey(state));
  const before = state === null ? [] : stepsAt(steps, state);
  return { chartWindow, zooms: before.length, undo: () => rezoom(undone(before, state!)) };
}

function View(props: ViewProps) {
  const { tab, now, one, moves, wrote, reads, itemSorts, onItemSorts } = props;
  const view = useDashboardView(now);
  const { answer, state } = view;
  const drawn = drawnBy(view);
  const { series, rows, table } = drawn;
  const words = useViewWords();
  // By's counts in the view's scope, kept while the tab stands there, its panel open or not; the
  // card reads none of them, so their updates re-render By's list alone.
  useQuery({ ...byCountsQuery(state === null ? '' : scopeKey(state)), notifyOnChangeProps: [] });
  const label = useValueLabels(namedIn(state, drawn.state));
  // A view drawn in another place starts at its top; Rows and Table draw one answer, of one place, each in its own box.
  const drawnAt = drawn.state === null ? undefined : placeKey(drawn.state);
  const mainScroll = useKeptScroll(tab.id, 'main', drawnAt);
  const tableScroll = useKeptScroll(tab.id, 'table', drawnAt);
  const drawerScroll = useKeptScroll(tab.id, 'drawer', drawerShows(state));
  // The list a conversation was opened from is held while that is read, for the way back.
  useQuery({ ...itemsQuery(listLeft(state)), enabled: false });
  const counting = useCountsPending(state);
  const { settling, place } = usePlaced(props, state, words);
  const heads = useMeasureHeads(state, answer, place, words);
  const [selection, selected] = useCallSelection(state);
  /** The view moved to `next` in place of the entry, the call it selects, where it does, pressed in `from`. */
  const placeInstead = (next: ViewState, from?: SelectedFrom) => {
    place(next, true);
    if (from !== undefined && next.call !== null) selected({ call: next.call, from });
  };
  const calls = useCallReads(state, placeInstead);
  const drills = useDrills(state, answer, place, calls);
  const focus = useFocus({ now, state, place, landed: (next) => settling(next).state });
  const drawer = useDrawer(state, placeInstead);
  // The main area's box and the drawer's, which the divider between them measures.
  const [body, setBody] = useState<HTMLDivElement | null>(null);
  const changing = view.changing || focus.opening || calls.opening;
  const line = useSeriesLine(series, words);
  const events = useSeriesEvents(line === null ? null : drawn.state, state);
  const windowing = useWindowing(props, view, line, place);
  return (
    <>
      <ViewBar tab={tab} now={now} one={one} moves={moves} state={state} words={words} window={windowIn(view, drawn.state)} onState={place} />
      <Banner failures={[view.failure, ...reads, wrote.failure]} onClose={(failure) => failure === wrote.failure && wrote.close()} />
      <div ref={setBody} className="dash-body">
        <div ref={table ? undefined : mainScroll.scrollRef} className={cn('dash-main', table && 'fit')} aria-busy={counting} data-testid="dashboard.main">
          {state !== null && <Scope state={state} label={label} words={words} onState={place} />}
          <section className={changing ? 'dash-card changing' : 'dash-card'} aria-label="View" aria-busy={changing} data-testid="dashboard.card">
            {state !== null && (
              <CardHead
                state={state}
                rows={rows}
                words={words}
                tools={line !== null && <WindowTools window={windowing.chartWindow} whole={line.wholeWords} steps={windowing.zooms} onUndo={windowing.undo} />}
                options={
                  isSeries(state) && series !== undefined ? (
                    <>
                      <WordsAgain />
                      <SeriesOptions state={state} series={series} zoom={view.zoom} events={events} words={words} onState={(next) => place(next, true)} />
                    </>
                  ) : null
                }
                onItems={drawer!.toggle}
                onState={place}
              />
            )}
            <div className="dash-chart">
              {heads === null ? (
                <p className="empty">Loading the view…</p>
              ) : (
                <ViewChart
                  view={view}
                  drawn={drawn}
                  heads={heads}
                  words={words}
                  label={label}
                  events={events}
                  chartWindow={windowing.chartWindow}
                  onLook={(next) => place(next, true)}
                  focus={focus}
                  drills={drills}
                  onItems={drawer?.list}
                  selection={selection}
                  tableRef={tableScroll.scrollRef}
                />
              )}
            </div>
          </section>
        </div>
        {state !== null && state.drawer && (
          <ItemsDrawer tab={tab.id} body={body} state={state} selection={selection} moves={drawer!} focus={focus} label={label} words={words} sorts={itemSorts} onSorts={onItemSorts} kept={drawerScroll} />
        )}
      </div>
      {heads !== null && <DragLayer layer={heads.layer} />}
      {state !== null && <WordsAgain />}
      {heads !== null && <WordsAgain />}
      {state?.presentation === 'table' && rows !== undefined && <WordsAgain />}
      {heads !== null && series !== undefined && <WordsAgain />}
    </>
  );
}

interface ViewBarProps extends Pick<ViewProps, 'tab' | 'now' | 'one' | 'moves'> {
  state: ViewState | null;
  words: Words;
  /** The window of time of the answer drawn; none while that is of another time. */
  window: Rows['window'] | undefined;
  onState: (next: ViewState) => void;
}

/** The global toolbar over the view: its time, Reset and Save view, with one view after its tab and before copy-plus. */
function ViewBar({ tab, now, one, moves, state, words, window, onState }: ViewBarProps) {
  return (
    <div className="dash-bar" role="toolbar" aria-label="Dashboard" data-testid="dashboard.toolbar">
      {one && <OneTab tab={tab} moves={moves} />}
      {state !== null && <TimePicker state={state} window={window} words={words} onTime={(time) => onState({ ...state, time, selected: null })} />}
      <span className="grow" />
      <ResetButton tab={tab} now={now} moves={moves} />
      <SaveViewButton tab={tab} now={now} />
      {one && <NewViewButton moves={moves} />}
    </div>
  );
}

interface ViewChartProps {
  view: DashboardView;
  drawn: Drawn;
  heads: Heads;
  words: Words;
  label: LabelOf;
  events: SeriesEvents | null;
  chartWindow: ChartWindow;
  /** Takes a change of the view's look, in place of the entry. */
  onLook: (next: ViewState) => void;
  focus: FocusMoves;
  drills: ReturnType<typeof useDrills>;
  /** Lists the items of a row, or of all; none before there is a state. */
  onItems: DrawerMoves['list'] | undefined;
  selection: CallSelection | null;
  /** The ref of the box a table scrolls in. */
  tableRef: KeptBox['scrollRef'];
}

/** What the view draws under its card's head: its answer as a series, as a table or as rows, whose controls lead somewhere only while the answer is of the view at hand. */
function ViewChart({ view, drawn, heads, words, label, events, chartWindow, onLook, focus, drills, onItems, selection, tableRef }: ViewChartProps) {
  const { answer, state, relative, zoom, inPlace } = view;
  const { series, rows, table } = drawn;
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

/** A tab out of sight: its view's answers held, never read, so that they stay for as long as the tab, its series' events, its drawer's list, the conversation read in it with its texts, its values' labels and its two counts with them. */
function KeptView({ now }: { now: string }) {
  const queryClient = useQueryClient();
  const { addEventListener, isConnected, requestId } = useSseContext();
  const address = useQuery({ ...addressQuery(queryClient, now), enabled: false });
  const state = address.data === undefined ? null : readState(stateOf(address.data.address));
  useQuery({ ...answerQuery(state === null ? 'rows' : shapeOf(state), state === null ? '' : answerKey(state)), enabled: false });
  useQuery({ ...eventsQuery(state === null ? '' : eventsKey(state)), enabled: false });
  const conversation = state === null ? null : readIn(state);
  useQuery({ ...itemsQuery(state === null ? '' : itemsKey(conversation === null ? state : itemLeft(state))), enabled: false });
  useQuery({ ...callsQuery(conversation ?? ''), enabled: false });
  useHeldTexts(conversation);
  useQuery({ ...quickFilterCountsQuery(state === null ? '' : countsKey(state), addEventListener, isConnected ? requestId : null), enabled: false });
  useQuery({ ...byCountsQuery(state === null ? '' : scopeKey(state)), notifyOnChangeProps: [] });
  useValueLabels(state === null ? [] : [...valuesNamed(state), ...drawerNamed(state), ...focusNamed(state)], false);
  return null;
}

/** By's count `count` followed over the stream while it is under way. */
function FollowedCount({ tasks, count }: { tasks: ByCountTasks; count: Count }) {
  useCountFollowed(tasks, count);
  return null;
}
