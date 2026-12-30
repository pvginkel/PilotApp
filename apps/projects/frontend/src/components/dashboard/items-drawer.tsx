/**
 * The drawer (F165.1; the mockup's `drawer.js`), a panel at the right of the main area in the form of the
 * app's side panel, which narrows the chart beside it, its width set at its left edge
 * (`drawer-divider.tsx`). It lists the items behind a row, or behind all of the view, as a table at the
 * grain picked in it, else the view's own (`lib/dashboard/items.ts`), or reads one conversation whole in
 * the list's place (`reader.tsx`). Its head says what the items are of; its cross and Esc close it.
 *
 * The table scrolls both ways inside the drawer, its headings in sight and no cell wrapping; a heading sorts
 * it, for the page alone. An item's name has its time under it. A press on the row of an item that holds
 * calls lists those, its name a button that does the same, with a way back to the list; one on a
 * conversation's or a call's reads the conversation, which the transcript's sign after its name says. An item
 * of a part a view can be opened on has the focus's ring under the pointer, or at rest where it is the focus.
 *
 * The list is a read of its own (`itemsQuery`), kept current as a figure is (F160.6), the table and its
 * scroll standing meanwhile; one that fails stands in the banner with its Retry (F160.8). It is always of
 * the view at hand: while another one is on its way, no item is listed. `ItemsList` reads it; what stands
 * is `ItemsBody`'s.
 */

import { memo, useLayoutEffect, useMemo, useRef, useState, type ReactNode, type Ref } from 'react';
import { useQuery } from '@tanstack/react-query';
import { ArrowLeft, X } from 'lucide-react';
import { useEscape } from 'pilot-ui';
import { useFailureShown } from '@/hooks/use-dashboard-view';
import type { CallSelection } from '@/hooks/use-call-selection';
import type { DrawerMoves } from '@/hooks/use-drawer';
import type { FocusMoves } from '@/hooks/use-focus';
import type { KeptBox } from '@/hooks/use-kept-scroll';
import { useWordsAgain } from '@/hooks/use-view-words';
import { dimensionLabel, type Words } from '@/lib/dashboard/describe';
import { DROPS, opensOn, ringOf } from '@/lib/dashboard/focus';
import {
  countWords,
  grainWords,
  inOrder,
  itemColumns,
  itemGrains,
  itemKey,
  listsCalls,
  NAME,
  nameOf,
  nameWords,
  readsOf,
  sortOf,
  sortPressed,
  TIME,
  timeOf,
  timeWords,
  type Item,
  type Items,
  type ItemSorts,
} from '@/lib/dashboard/items';
import { itemsQuery } from '@/lib/dashboard/queries';
import { readIn } from '@/lib/dashboard/reader';
import { asked, openedNamed, rowDimension, type LabelOf } from '@/lib/dashboard/scope';
import type { Sort } from '@/lib/dashboard/sorts';
import { itemsKey, type ViewState } from '@/lib/dashboard/state';
import { APP_LAYERS } from '@/lib/keys';
import { useUiStateInstrumentation } from '@/lib/test/ui-state';
import { cn } from '@/lib/utils';
import { DrawerDivider } from './drawer-divider';
import { FocusButton } from './focus-ring';
import { Reader } from './reader';
import { TranscriptSign } from './transcript-sign';

interface ItemsDrawerProps {
  /** The tab whose drawer it is, by its id. */
  tab: string;
  /** The box that holds it and the main area, once drawn. */
  body: HTMLElement | null;
  state: ViewState;
  /** The call selected in the conversation it reads; none where none is. */
  selection: CallSelection | null;
  moves: DrawerMoves;
  focus: FocusMoves;
  /** The words of the values its head names (`drawerNamed`). */
  label: LabelOf;
  words: Words;
  /** The sorts the page holds, and their keeping. */
  sorts: ItemSorts;
  onSorts: (sorts: ItemSorts) => void;
  /** The box that scrolls, the list's or the conversation's, whose scroll the tab keeps. */
  kept: KeptBox;
}

export function ItemsDrawer({ tab, body, selection, kept, ...list }: ItemsDrawerProps) {
  const { state, moves } = list;
  const conversation = readIn(state);
  return (
    <DrawerFrame body={body} reads={conversation !== null} onClose={moves.close}>
      {conversation === null ? <ItemsList {...list} scrollRef={kept.scrollRef} /> : <Reader key={conversation} tab={tab} conversation={conversation} selection={selection} moves={moves} kept={kept} />}
    </DrawerFrame>
  );
}

interface DrawerFrameProps extends Pick<ItemsDrawerProps, 'body'> {
  /** It reads a conversation, in place of its list. */
  reads: boolean;
  /** Esc's press. */
  onClose: () => void;
  children: ReactNode;
}

/** The drawer around the list or the conversation: the divider at its left edge, its panel, and Esc. */
export function DrawerFrame({ body, reads, onClose, children }: DrawerFrameProps) {
  const [drawer, setDrawer] = useState<HTMLElement | null>(null);
  useEscape(APP_LAYERS.drawer, true, onClose);
  return (
    <>
      <DrawerDivider body={body} drawer={drawer} />
      <aside ref={setDrawer} className="dash-drawer" aria-label={reads ? 'Conversation' : 'Items'} data-testid="dashboard.drawer">
        {children}
      </aside>
    </>
  );
}

interface ItemsListProps extends Omit<ItemsDrawerProps, 'tab' | 'body' | 'selection' | 'kept'> {
  /** The ref of the box the list scrolls in. */
  scrollRef: Ref<HTMLDivElement>;
}

function ItemsList(list: ItemsListProps) {
  useWordsAgain();
  const key = itemsKey(list.state);
  const query = useQuery(itemsQuery(key));
  useFailureShown(query);
  useUiStateInstrumentation('dashboard.items', { isLoading: query.isFetching, error: query.error, getReadyMetadata: () => ({ key }), getErrorMetadata: () => ({ key }) });
  return <ItemsBody {...list} items={query.data} fetching={query.isFetching} failed={query.isError} />;
}

interface ItemsBodyProps extends ItemsListProps {
  /** The items of the view at hand; none until they have come. */
  items: Items | undefined;
  /** They are being read, or read again. */
  fetching: boolean;
  /** Their read failed. */
  failed: boolean;
}

/** The list as it stands: its head, its line with the count and the grain, and its table. */
export function ItemsBody({ state, moves, focus, label, words, sorts, onSorts, scrollRef, items, fetching, failed }: ItemsBodyProps) {
  const sort = items === undefined ? null : sortOf(items, sorts);

  // The table is drawn anew by what it lists alone: what a press in it does is read as it is pressed.
  const latest = useRef({ moves, focus, sorts, onSorts });
  useLayoutEffect(() => {
    latest.current = { moves, focus, sorts, onSorts };
  });
  const [acts] = useState<TableActs>(() => ({
    sort: (of, column) => latest.current.onSorts(sortPressed(of, latest.current.sorts, column)),
    open: (items, item) => {
      const reads = readsOf(items, item);
      if (reads === null) latest.current.moves.open(items.grain.key, item);
      else latest.current.moves.read(reads.conversation, reads.call, reads.name);
    },
    focus: (grain, item) => latest.current.focus.open(grain, itemKey(item)!, nameOf(item)),
    drop: () => latest.current.focus.drop(),
  }));
  return (
    <>
      <DrawerHead state={state} label={label} words={words} onClose={moves.close} />
      <div className="dash-drawer-body">
        <div className="dash-drawer-line">
          {state.item !== null && (
            <button type="button" className="btn btn-sm" onClick={moves.back} data-testid="dashboard.drawer.back">
              <ArrowLeft className="icon" aria-hidden="true" /> Back
            </button>
          )}
          <span className="count" data-testid="dashboard.drawer.count">
            {items === undefined ? '' : countWords(items)}
          </span>
          {state.item === null && (
            <select className="field" aria-label="The items’ grain" value={state.itemGrain ?? items?.grain.key ?? ''} onChange={(event) => moves.grain(event.target.value)} data-testid="dashboard.drawer.grain">
              {state.itemGrain === null && items === undefined && <option value="" />}
              {itemGrains(words.measures).map((grain) => (
                <option key={grain.key} value={grain.key}>
                  {grain.label}
                </option>
              ))}
            </select>
          )}
        </div>
        <div ref={scrollRef} className="dash-tablewrap" aria-busy={fetching} data-testid="dashboard.drawer.list">
          <div>
            {items === undefined || sort === null ? (
              <p className="empty">{failed ? 'The items did not load' : 'Loading the items…'}</p>
            ) : items.items.length === 0 ? (
              <p className="empty" data-testid="dashboard.drawer.empty">
                Nothing in this scope
              </p>
            ) : (
              <ItemsTable items={items} column={sort.column} direction={sort.direction} dimensions={words.dimensions} acts={acts} />
            )}
          </div>
        </div>
      </div>
    </>
  );
}

interface DrawerHeadProps {
  state: ViewState;
  label: LabelOf;
  words: Words;
  onClose: () => void;
}

/** What the items are: the By and its row, or All, then the item whose calls are listed. */
function DrawerHead({ state, label, words, onClose }: DrawerHeadProps) {
  const of = `Items of ${dimensionLabel(words.dimensions, asked(state, words.dimensions))}`;
  const row = state.selected === null ? 'All' : label(rowDimension(state), state.selected.value);
  const named = state.item === null ? null : openedNamed(state.item);
  const item = named === null ? null : `${grainWords(words.measures, state.item!.grain)} ${label(named.dimension, named.value)}`;
  return (
    <div className="dash-drawer-head">
      <div className="title" title={`${of} ${row}${item === null ? '' : ` › ${item}`}`} data-testid="dashboard.drawer.title">
        <span className="of">{of}</span> <b>{row}</b>
        {item !== null && <span className="of"> › {item}</span>}
      </div>
      <button type="button" className="btn btn-ghost btn-sm btn-icon" title="Close" aria-label="Close" onClick={onClose} data-testid="dashboard.drawer.close">
        <X className="icon" aria-hidden="true" />
      </button>
    </div>
  );
}

/** What a press in the table does; the same functions for as long as the drawer is open. */
interface TableActs {
  sort: (items: Items, column: string) => void;
  open: (items: Items, item: Item) => void;
  focus: (grain: string, item: Item) => void;
  drop: () => void;
}

interface ItemsTableProps {
  items: Items;
  /** The sort it stands in. */
  column: string;
  direction: Sort['direction'];
  dimensions: Words['dimensions'];
  acts: TableActs;
}

/** A cell by what its column holds: a figure at its right, a part's name cut to its room. */
const CELLS = { figure: 'num', part: 'part', attribute: undefined };

const ItemsTable = memo(function ItemsTable({ items, column, direction, dimensions, acts }: ItemsTableProps) {
  const columns = itemColumns(items);
  const order = useMemo(() => inOrder(items, { column, direction }), [items, column, direction]);
  const { key: grain } = items.grain;
  const part = dimensions?.dimensions?.find((dimension) => dimension.key === grain);
  // The answer marks the focus wherever it is an item.
  const rings = items.items.map((item) => ringOf(part, { key: itemKey(item), holds: item.focus }, null));
  const ringed = rings.some((ring) => ring !== null);
  const heading = (key: string, words: string) => (
    <button type="button" className={cn('sort', column === key && 'on')} aria-pressed={column === key} onClick={() => acts.sort(items, key)} data-testid="dashboard.drawer.sort">
      {words}
      {column === key && <span className="arr">{direction === 'asc' ? '▲' : '▼'}</span>}
    </button>
  );
  return (
    <table className="dash-table">
      <thead>
        <tr>
          {ringed && <th className="ringcell" />}
          <th className="lab">
            {heading(NAME, nameWords(items))}
            {heading(TIME, timeWords(items))}
          </th>
          {columns.map(({ key, label, kind }) => (
            <th key={key} className={CELLS[kind]}>
              {heading(key, label)}
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        {order.map((at) => {
          const item = items.items[at];
          const ring = rings[at];
          const name = nameOf(item);
          const time = timeOf(items, item);
          const reads = readsOf(items, item) !== null;
          const leads = reads || listsCalls(items, item);
          const said = name ?? time ?? '';
          return (
            <tr key={at} className={cn(item.focus && 'focus', leads && 'press')} onClick={leads ? () => acts.open(items, item) : undefined} data-key={itemKey(item) ?? '~'} data-testid="dashboard.drawer.item">
              {ringed && (
                <td className="ringcell">
                  {ring !== null && <FocusButton ring={ring} title={ring === 'rest' ? DROPS : opensOn(part!)} onPress={() => (ring === 'rest' ? acts.drop() : acts.focus(grain, item))} />}
                </td>
              )}
              <td className={cn('lab', reads && 'reads')}>
                {leads ? (
                  <button type="button" className="t" title={said} data-testid="dashboard.drawer.item.name">
                    {said}
                  </button>
                ) : (
                  <div className="t" title={said} data-testid="dashboard.drawer.item.name">
                    {said}
                  </div>
                )}
                {reads && <TranscriptSign />}
                {name !== null && time !== null && (
                  <div className="at" data-testid="dashboard.drawer.item.at">
                    {time}
                  </div>
                )}
              </td>
              {columns.map(({ key, kind, words }) => (
                <td key={key} className={CELLS[kind]} title={kind === 'part' ? words(item) : undefined} data-testid="dashboard.drawer.item.cell">
                  {words(item)}
                </td>
              ))}
            </tr>
          );
        })}
      </tbody>
    </table>
  );
});
