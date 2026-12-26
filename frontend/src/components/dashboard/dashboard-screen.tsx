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
 * Refresh (F160.7): the screen reads again by itself.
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
import { useCallSelection, type SelectedFrom } from '@/hooks/use-call-selection';
import { useChartWindow } from '@/hooks/use-chart-window';
import { ReadFailures, shapeOf, useDashboardView, type Failure } from '@/hooks/use-dashboard-view';
import { useDrawer } from '@/hooks/use-drawer';
import { useDrills } from '@/hooks/use-drills';
import { useFocus } from '@/hooks/use-focus';
import { useKeptScroll } from '@/hooks/use-kept-scroll';
import { useMeasureHeads } from '@/hooks/use-measure-heads';
import { useHeldTexts } from '@/hooks/use-reader-texts';
import { ScreenInView } from '@/hooks/use-screens';
import { useSeriesEvents } from '@/hooks/use-series-events';
import { useViewTabMoves, useViewTabs, useViewTabsAt, type ViewTab } from '@/hooks/use-view-tabs';
import { useValueLabels } from '@/hooks/use-value-labels';
import { useViewWords } from '@/hooks/use-view-words';
import { WriteFailures } from '@/hooks/use-view-writes';
import { useWalkReads } from '@/hooks/use-walk-reads';
import { byCountsQuery, type ByCountTasks, type Count } from '@/lib/dashboard/by-counts';
import { itemLeft, UNSORTED, type ItemSorts } from '@/lib/dashboard/items';
import { addressQuery, answerQuery, callsQuery, eventsQuery, itemsQuery, knowNormal, quickFilterCountsQuery, stateOf } from '@/lib/dashboard/queries';
import { readIn } from '@/lib/dashboard/reader';
import { drawerNamed, focusNamed, valuesNamed } from '@/lib/dashboard/scope';
import { seriesLine } from '@/lib/dashboard/series-window';
import { settle } from '@/lib/dashboard/sorts';
import { answerKey, countsKey, eventsKey, formKey, isSeries, itemsKey, placeKey, readState, scopeKey, writeState, type ViewState } from '@/lib/dashboard/state';
import { stepped, stepsAt, undone, windowed, type Steps } from '@/lib/dashboard/window';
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
                    <ViewsPanel key={at.id} tab={at} moves={moves} wrote={wrote} />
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

function View({ tab, now, one, moves, wrote, reads, steps, onSteps, itemSorts, onItemSorts }: ViewProps) {
  const queryClient = useQueryClient();
  const view = useDashboardView(now);
  const { answer, state } = view;
  const series = answer !== undefined && 'points' in answer ? answer : undefined;
  const rows = answer !== undefined && 'rows' in answer ? answer : undefined;
  const { dimensions, time: weeks } = useViewWords();
  // By's counts in the view's scope, kept while the tab stands there, its panel open or not; the
  // card reads none of them, so their updates re-render By's list alone.
  useQuery({ ...byCountsQuery(state === null ? '' : scopeKey(state)), notifyOnChangeProps: [] });
  const drawn = answer === undefined ? null : readState(stateOf(answer.address));
  // The focus of the series drawn is named until the next one is.
  const label = useValueLabels([...(state === null ? [] : [...valuesNamed(state), ...drawerNamed(state)]), ...(drawn === null ? [] : focusNamed(drawn))]);
  const inTime = drawn !== null && state !== null && JSON.stringify(drawn.time) === JSON.stringify(state.time);
  // The answer's window, where the answer drawn is of the time shown.
  const window = inTime ? answer!.window : undefined;
  const mainScroll = useKeptScroll(tab.id, 'main', '');
  const tableScroll = useKeptScroll(tab.id, 'table', '');
  const conversation = state === null ? null : readIn(state);
  const drawerScroll = useKeptScroll(tab.id, 'drawer', state === null ? undefined : conversation !== null ? `conversation ${conversation}` : state.drawer ? itemsKey(state) : null);
  // The list a conversation was opened from is held while that is read, for the way back.
  useQuery({ ...itemsQuery(state === null || conversation === null ? '' : itemsKey(itemLeft(state))), enabled: false });
  const table = view.table && series === undefined;
  const openedRead = useQuery({ ...addressQuery(queryClient, tab.opened ?? ''), enabled: tab.opened !== null });
  const opened = openedRead.data === undefined ? null : readState(stateOf(openedRead.data.address));
  /** The view moved to `next`, on the sort the tab remembers there. */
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
  const heads = useMeasureHeads(state, answer, place);
  const [selection, selected] = useCallSelection(state);
  /** The view moved to `next` in place of the entry, the call it selects, where it does, pressed in `from`. */
  const placeInstead = (next: ViewState, from?: SelectedFrom) => {
    place(next, true);
    if (from !== undefined && next.call !== null) selected({ call: next.call, from });
  };
  const calls = useCallReads(state, placeInstead);
  const drills = useDrills(state, answer, place, calls);
  const focus = useFocus({ now, state, place, landed: (next) => settling(next).state });
  const ringed = view.inPlace ? focus : undefined;
  const drawer = useDrawer(state, placeInstead);
  const listItems = view.inPlace ? drawer?.list : undefined;
  // The main area's box and the drawer's, which the divider between them measures.
  const [body, setBody] = useState<HTMLDivElement | null>(null);
  const inColor = state !== null && answer !== undefined && (answer.color?.key ?? null) === state.color;
  const light = inColor ? (lit: ViewState['lit']) => place({ ...state, lit }, true) : undefined;
  const changing = view.changing || focus.opening || calls.opening;
  const line = useMemo(() => (series === undefined ? null : seriesLine(series, { dimensions, time: weeks })), [series, dimensions, weeks]);
  const events = useSeriesEvents(line === null ? null : drawn, state);
  const rezoom = (next: Steps) => {
    onSteps(next);
    place({ ...state!, zoom: next.zoom }, true);
  };
  const chartWindow = useChartWindow(
    { line, zoom: view.zoom, write: view.inPlace ? (zoom, zoomed) => rezoom(stepped(steps, state!, zoom, zoomed)) : null },
    state === null ? '' : placeKey(state),
  );
  const before = state === null ? [] : stepsAt(steps, state);
  return (
    <>
      <div className="dash-bar" role="toolbar" aria-label="Dashboard" data-testid="dashboard.toolbar">
        {one && <OneTab tab={tab} moves={moves} />}
        {state !== null && <TimePicker state={state} window={window} onTime={(time) => place({ ...state, time, selected: null })} />}
        <span className="grow" />
        <ResetButton tab={tab} now={now} moves={moves} />
        <SaveViewButton tab={tab} now={now} />
        {one && <NewViewButton moves={moves} />}
      </div>
      <Banner failures={[view.failure, ...reads, wrote.failure]} onClose={(failure) => failure === wrote.failure && wrote.close()} />
      <div ref={setBody} className="dash-body">
        <div ref={table ? undefined : mainScroll.scrollRef} className={cn('dash-main', table && 'fit')} data-testid="dashboard.main">
          {state !== null && <Scope state={state} label={label} onState={place} />}
          <section className={changing ? 'dash-card changing' : 'dash-card'} aria-label="View" aria-busy={changing} data-testid="dashboard.card">
            {state !== null && (
              <CardHead
                state={state}
                rows={rows}
                tools={line !== null && <WindowTools window={chartWindow} whole={line.wholeWords} steps={before.length} onUndo={() => rezoom(undone(before, state))} />}
                options={isSeries(state) && series !== undefined ? <SeriesOptions state={state} series={series} zoom={view.zoom} events={events} onState={(next) => place(next, true)} /> : null}
                onItems={drawer!.toggle}
                onState={place}
              />
            )}
            <div className="dash-chart">
              {heads === null ? (
                <p className="empty">Loading the view…</p>
              ) : (
                <>
                  <Refused heads={heads} />
                  {series !== undefined && (
                    <SeriesChart
                      series={series}
                      heads={heads}
                      draw={heads.state.draw}
                      markers={heads.state.markers}
                      events={events}
                      eventKinds={heads.state.events}
                      relative={view.relative}
                      onLit={light}
                      focus={drawn!.focus === null ? null : label(drawn!.focus.dimension, drawn!.focus.key)}
                      onDropFocus={ringed?.drop}
                      zoom={view.zoom}
                      chartWindow={chartWindow}
                      drill={drills.series}
                    />
                  )}
                  {rows !== undefined && (table ? <RowsTable rows={rows} heads={heads} onItems={listItems} scrollRef={tableScroll.scrollRef} /> : <RowsChart rows={rows} heads={heads} relative={view.relative} onLit={light} onDrill={drills.rows} selection={selection} onItems={listItems} focus={ringed} />)}
                </>
              )}
            </div>
          </section>
        </div>
        {state !== null && state.drawer && (
          <ItemsDrawer tab={tab.id} body={body} state={state} selection={selection} moves={drawer!} focus={focus} label={label} sorts={itemSorts} onSorts={onItemSorts} kept={drawerScroll} />
        )}
      </div>
      {heads !== null && <DragLayer layer={heads.layer} />}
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
