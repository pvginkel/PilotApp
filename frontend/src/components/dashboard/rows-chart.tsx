/**
 * The Rows presentation (F163.3; the mockup's `rows.js`), drawn from its geometry (`rows-layout.ts`) at the
 * card's width, down to 320 px: the legend of the color's values, each with the first stacked measure's
 * amount and its share of All, which lights them; the headings' row, the page's own elements over the chart's
 * columns, in sight while the rows scroll; the All row; a row per value of the By, its label cut to its
 * column, its time under it where the By's values have one; each measure's bar, split by the color, and
 * figure; the peers' median per column. A measure's heading is its column's (`measure-heads.tsx`), its slot
 * the column's width. Past 40 rows, Show all draws up to 1,000 until what is shown changes. A row is a button
 * where the view drills into its value, or where it is a Call's, whose conversation a press reads, the
 * transcript's sign after its label (`onDrill`, by its place in the answer). The row of the call selected in
 * the reader is marked, and brought into sight or held where it was pressed (`use-selected-row.ts`). Under
 * the pointer a row has the items' sign, which opens the drawer on what is behind it (`row-control.tsx`), as
 * a press on the All row opens it on all, the rows standing where they were pressed. The rows that hold the
 * focus stand first, each with its ring, which drops it; a row of a value a view can be opened on has one
 * under the pointer, which opens it (`focus-ring.tsx`); the label is cut short of both. What follows the
 * pointer (`rows-pointer.ts`, `use-chart-pointer.ts`), its panel, over a label its whole name, and the
 * crosshair over the columns, is drawn by hand.
 */

import { useRef, useState, type CSSProperties, type KeyboardEvent, type RefObject } from 'react';
import type { CallSelection } from '@/hooks/use-call-selection';
import { useChartBox } from '@/hooks/use-chart-box';
import { useChartPointer } from '@/hooks/use-chart-pointer';
import type { RowsDrill } from '@/hooks/use-drills';
import type { FocusMoves } from '@/hooks/use-focus';
import type { Heads } from '@/hooks/use-measure-heads';
import { useSelectedRow } from '@/hooks/use-selected-row';
import { useViewWords } from '@/hooks/use-view-words';
import { timeWords } from '@/lib/dashboard/describe';
import { whole } from '@/lib/dashboard/figures';
import { DROPS, opensOn, ringOf, type Ring } from '@/lib/dashboard/focus';
import { legendOf } from '@/lib/dashboard/legend';
import { valueShown } from '@/lib/dashboard/palette';
import { stateOf } from '@/lib/dashboard/queries';
import { layOut, SHOW_ALL, TRANSCRIPT_SIZE, type Layout, type Rows } from '@/lib/dashboard/rows-layout';
import { rowsCross, rowsTip, rowsUnder } from '@/lib/dashboard/rows-pointer';
import { placeKey, readState, type ViewState } from '@/lib/dashboard/state';
import { cn } from '@/lib/utils';
import { FocusRing } from './focus-ring';
import { Legend } from './legend';
import { paintLit } from './lit-paint';
import { MeasureHead } from './measure-heads';
import { paintCross } from './pointer-paint';
import { RowControl } from './row-control';
import { TranscriptSign } from './transcript-sign';

interface RowsChartProps {
  rows: Rows;
  heads: Heads;
  relative: boolean;
  /** Takes the color's values a press on the legend lights; none while the rows drawn are not in the view's color. */
  onLit: ((lit: ViewState['lit']) => void) | undefined;
  onDrill: RowsDrill | undefined;
  /** The call selected in the reader, whose row is marked where the rows are Calls. */
  selection: CallSelection | null;
  /** Opens the drawer on the items of a row, or of all with none; none while the rows drawn are not the view's. */
  onItems: ((row: Row | null) => void) | undefined;
  /** What the rings do; none while the rows drawn are not the view's. */
  focus: FocusMoves | undefined;
}

type Row = Rows['rows'][number];

const keyOf = ({ key }: Row) => (key === null ? null : String(key));

/** What stands for the items behind a row, and what a press on it and on the All row does. */
const ITEMS = '≡';
const ITEMS_OF_ROW = 'The items behind this row';
const ITEMS_OF_ALL = 'All items';

/** Whether a row is that of the call selected: one whose press reads a conversation is a Call's. */
const isSelected = ({ transcript, key }: Layout['rows'][number], selection: CallSelection | null) => selection !== null && transcript !== null && key === String(selection.call);

/** The drawer's list of the row `selected`, or of all with none, in the place `state` is in. */
const listOf = (state: ViewState, selected: ViewState['selected']) => JSON.stringify([placeKey(state), selected]);

export function RowsChart({ rows, heads, relative, onLit, onDrill, selection, onItems, focus }: RowsChartProps) {
  const holder = useRef<HTMLDivElement>(null);
  const { width, measure } = useChartBox(holder);
  // Show all holds for the answer it was asked on.
  const [allFor, setAllFor] = useState<string | null>(null);
  const all = allFor === rows.address;
  const words = useViewWords();
  const drawn = readState(stateOf(rows.address));
  const part = words.dimensions?.dimensions?.find((dimension) => dimension.key === rows.by.key);
  const ring = (row: Row) => ringOf(part, { key: keyOf(row), holds: row.focus }, drawn.focus);
  const layout = width > 0 && measure !== null ? layOut(rows, { width, relative, all, measure, names: heads.names, ringOf: ring }) : null;
  const cross = useRef<SVGGElement>(null);
  const time = timeWords(drawn.time, words);
  const tip = useRef<HTMLDivElement>(null);
  const pointer = useChartPointer(tip, (at) => {
    if (cross.current === null || layout === null || measure === null) return [];
    paintCross(cross.current, at === null ? [] : rowsCross(layout, at, measure));
    const hit = at === null ? null : rowsUnder(layout, at);
    return hit === null ? [] : rowsTip(rows, layout, hit, heads.names, time);
  });
  const drill: RowsDrill = (index) => {
    const act = onDrill?.(index) ?? null;
    return act === null
      ? null
      : () => {
          pointer.leave();
          act();
        };
  };
  // What was last asked for among the rows, the items of one or of all.
  const [listed, setListed] = useState<string | null>(null);
  const lists = heads.state.drawer && listed === listOf(heads.state, heads.state.selected);
  useSelectedRow(holder, selection, layout !== null && layout.rows.some((row) => isSelected(row, selection)), lists);
  const legend = legendOf(rows, heads.names);
  const press = (index: number, at: Ring) => {
    pointer.leave();
    const row = rows.rows[index];
    if (at === 'rest') focus!.drop();
    else focus!.open(rows.by.key, keyOf(row)!, row.label);
  };
  const rings: Rings = { over: pointer.leave, press: focus === undefined ? undefined : press, opens: part === undefined ? '' : opensOn(part) };
  const list =
    onItems === undefined
      ? undefined
      : (index: number | null) => {
          pointer.leave();
          const row = index === null ? null : rows.rows[index];
          setListed(listOf(heads.state, row === null ? null : { value: keyOf(row) }));
          onItems(row);
        };
  return (
    <>
      {legend !== null && <Legend legend={legend} lit={heads.state.lit} onLit={onLit} show={(values, lit) => paintLit(holder.current!, values, lit)} />}
      <div ref={holder} className="bars">
        {layout !== null && (
          <>
            <Headings layout={layout} heads={heads} />
            {layout.rows.length === 0 ? (
              <div className="empty" data-testid="dashboard.empty">
                Nothing in this scope
              </div>
            ) : (
              <Plot layout={layout} selection={selection} onDrill={drill} onItems={list} rings={rings} surface={pointer.surface} cross={cross} />
            )}
            {layout.total > layout.shown && (
              <div className="showall" data-testid="dashboard.cut">
                The first {whole(layout.shown)} of {whole(layout.total)} rows, in this order
                {all ? (
                  ` (show all: at most ${whole(SHOW_ALL)})`
                ) : (
                  <>
                    {' · '}
                    <button type="button" className="btn btn-sm" onClick={() => setAllFor(rows.address)} title={`Raise the cap to ${whole(SHOW_ALL)} until what is shown changes`}>
                      {layout.total > SHOW_ALL ? `Show the first ${whole(SHOW_ALL)}` : `Show all ${whole(layout.total)}`}
                    </button>
                  </>
                )}
              </div>
            )}
          </>
        )}
      </div>
      <div ref={tip} className="dash-tip" hidden data-testid="dashboard.tip" />
    </>
  );
}

/** The headings' row: the By and n, each measure's heading at its column's start, the columns' rules through it. */
function Headings({ layout, heads }: { layout: Layout; heads: Heads }) {
  const { head } = layout;
  return (
    <div className="dash-heads rowheads" style={{ width: layout.width, height: head.height }} data-testid="dashboard.heads">
      <svg width={layout.width} height={head.height} className="chart rowschart" aria-hidden="true">
        {layout.rules.map((x) => (
          <line key={x} x1={x} x2={x} y1={2} y2={head.height} className="grid" />
        ))}
      </svg>
      <span className="colhead" style={{ left: 6, maxWidth: head.by.room }} data-testid="dashboard.heads.by">
        <span className="t">{head.by.words}</span>
      </span>
      <span className="colhead" style={{ right: head.nRight }} title="The items behind the first measure">
        <span className="t">n</span>
      </span>
      {head.columns.map((column, index) => (
        <div key={index} className="mslot" style={{ left: column.x, width: column.width }} data-slot={index}>
          <MeasureHead heads={heads} j={index} cut={column} />
        </div>
      ))}
    </div>
  );
}

/** The rows' rings: what one under the pointer opens, in words, what a press on a row's does, and what the pointer over one takes away. */
interface Rings {
  opens: string;
  press: ((index: number, at: Ring) => void) | undefined;
  over: () => void;
}

/** A bar's part in its hue, muted with the color's value it is of. */
const segmentStyle = ({ fill, value }: Layout['rows'][number]['cells'][number]['segments'][number]): CSSProperties =>
  value === null ? { fill } : { fill, ['--shown' as string]: valueShown(value) };

interface PlotProps {
  layout: Layout;
  /** The call selected, whose row is marked. */
  selection: CallSelection | null;
  onDrill: RowsDrill;
  /** Takes a row's place, or none for all. */
  onItems: ((index: number | null) => void) | undefined;
  rings: Rings;
  surface: ReturnType<typeof useChartPointer>['surface'];
  /** The crosshair's node, rendered empty. */
  cross: RefObject<SVGGElement | null>;
}

function Plot({ layout, selection, onDrill, onItems, rings, surface, cross }: PlotProps) {
  const { all, focusEnd } = layout;
  const acts = layout.rows.map((_, index) => onDrill(index));
  /** The props of what is a button named `label` that does `act`; none for one that does nothing. */
  const press = (label: string, act: (() => void) | null) =>
    act === null
      ? {}
      : {
          role: 'button',
          tabIndex: 0,
          'aria-label': label,
          onClick: act,
          onKeyDown: (event: KeyboardEvent) => {
            if (event.key !== 'Enter' && event.key !== ' ') return;
            event.preventDefault();
            act();
          },
        };
  /** Where a sign stands in its row, and what the pointer over it takes away. */
  const signIn = (row: Layout['rows'][number]) => ({ y: row.first, top: row.y, height: layout.rowHeight - 2, onOver: rings.over });
  return (
    <svg width={layout.width} height={layout.height} className="chart rowschart" {...surface} data-testid="dashboard.rows">
      {layout.rules.map((x) => (
        <line key={x} x1={x} x2={x} y1={0} y2={layout.height - 2} className="grid" />
      ))}
      <g className="allrow" {...press(ITEMS_OF_ALL, onItems === undefined ? null : () => onItems(null))} data-testid="dashboard.all">
        <rect x={0} y={all.y} width={layout.width} height={all.height} rx={4} className="allbg" />
        <text x={6} y={all.baseline} className="alltext">
          {all.words}
        </text>
        <text x={layout.nX} y={all.baseline} className="muted" textAnchor="end">
          {all.n}
        </text>
        {all.values.map((value, index) => (
          <text key={index} x={value.x} y={all.baseline} className="alltext" data-testid="dashboard.all.value">
            {value.words}
          </text>
        ))}
      </g>
      <line x1={0} x2={layout.width} y1={layout.top - 2} y2={layout.top - 2} className="grid" />
      {layout.rows.map((row, index) => (
        <g
          key={index}
          className={cn('row', row.marked && 'marked', row.focus && 'focus', isSelected(row, selection) && 'sel', acts[index] !== null && 'drill')}
          aria-current={isSelected(row, selection) || undefined}
          {...press(row.whole, acts[index])}
          data-key={row.key}
          data-testid="dashboard.row"
        >
          <rect x={0} y={row.y} width={layout.width} height={layout.rowHeight - 2} rx={4} className="bg" />
          <text x={6} y={row.first} className={cn('lab', row.hover !== row.label && 'rest')} data-testid="dashboard.row.label">
            {row.label}
          </text>
          {row.hover !== row.label && (
            <text x={6} y={row.first} className="lab hover" data-testid="dashboard.row.label.hover">
              {row.hover}
            </text>
          )}
          {row.transcript !== null && (
            <>
              <TranscriptSign size={TRANSCRIPT_SIZE} x={row.transcript.rest} y={row.transcript.y} className={cn('lab', row.hover !== row.label && 'rest')} />
              {row.hover !== row.label && <TranscriptSign size={TRANSCRIPT_SIZE} x={row.transcript.hover} y={row.transcript.y} className="lab hover" />}
            </>
          )}
          {row.at !== null && (
            <text x={6} y={row.second} className="muted at" data-testid="dashboard.row.at">
              {row.at}
            </text>
          )}
          <text x={layout.nX} y={row.first} className="muted" textAnchor="end">
            {row.n}
          </text>
          {row.cells.map((cell, column) => (
            <g key={column}>
              {cell.segments.map((segment, part) => (
                <rect key={part} x={segment.x} y={row.barY} width={segment.width} height={layout.barHeight} className="bseg" style={segmentStyle(segment)} />
              ))}
              {cell.mark !== null && <rect x={cell.mark.x} y={row.barY + layout.barHeight + 1} width={cell.mark.width} height={2.5} className="markline" />}
              <text x={cell.text.x} y={row.barY + layout.barHeight / 2 + 4} className="muted" data-testid="dashboard.row.value">
                {cell.text.words}
              </text>
            </g>
          ))}
          {row.ring !== null && (
            <FocusRing
              ring={row.ring}
              x={layout.ringX}
              {...signIn(row)}
              title={row.ring === 'rest' ? DROPS : rings.opens}
              onPress={rings.press && (() => rings.press!(index, row.ring!))}
            />
          )}
          <RowControl sign={ITEMS} x={layout.itemsX} {...signIn(row)} title={ITEMS_OF_ROW} onPress={onItems && (() => onItems(index))} testId="dashboard.row.items" />
        </g>
      ))}
      {focusEnd !== null && <line x1={0} x2={layout.width} y1={focusEnd} y2={focusEnd} className="focusend" />}
      {layout.medians.map((median, index) => (
        <g key={index}>
          <line x1={median.x} x2={median.x} y1={layout.top - 2} y2={layout.bottom} className="medtick" />
          <g>
            <title>{median.title}</title>
            <text x={median.labelX} y={layout.bottom + 28} className="medlab" textAnchor="middle" data-testid="dashboard.median">
              {median.words}
            </text>
          </g>
        </g>
      ))}
      <g ref={cross} className="cross-layer" data-testid="dashboard.cross" />
    </svg>
  );
}
