/**
 * The Rows presentation (F163.3; the mockup's `rows.js`), drawn from its geometry
 * (`rows-layout.ts`) at the card's width, down to 320 px: the legend of the color's values, each
 * with the first stacked measure's amount and its share of All; the headings' row, the page's own
 * elements over the chart's columns, in sight while the rows scroll; the All row; a row per value
 * of the By, its label cut to its column, its time under it where the By's values have one; each
 * measure's bar, split by the color, and figure; the peers' median per column. A measure's heading is its column's (`measure-heads.tsx`), its slot
 * the column's width. Past 40 rows, Show all draws up to 1,000 until what is shown changes.
 * A row is a button where the view drills into its value (`onDrill`, by its place in the answer).
 * What follows the pointer (`rows-pointer.ts`, `use-chart-pointer.ts`), its panel, over a label its
 * whole name, and the crosshair over the columns, is drawn by hand.
 */

import { useRef, useState, type KeyboardEvent, type RefObject } from 'react';
import { useChartBox } from '@/hooks/use-chart-box';
import { useChartPointer } from '@/hooks/use-chart-pointer';
import type { Heads } from '@/hooks/use-measure-heads';
import { useViewWords } from '@/hooks/use-view-words';
import { timeWords } from '@/lib/dashboard/describe';
import { whole } from '@/lib/dashboard/figures';
import { legendOf } from '@/lib/dashboard/legend';
import { stateOf } from '@/lib/dashboard/queries';
import { layOut, SHOW_ALL, type Layout, type Rows } from '@/lib/dashboard/rows-layout';
import { rowsCross, rowsTip, rowsUnder } from '@/lib/dashboard/rows-pointer';
import { readState } from '@/lib/dashboard/state';
import { cn } from '@/lib/utils';
import { Legend } from './legend';
import { MeasureHead } from './measure-heads';
import { paintCross } from './pointer-paint';

interface RowsChartProps {
  rows: Rows;
  heads: Heads;
  relative: boolean;
  onDrill: ((index: number) => void) | undefined;
}

export function RowsChart({ rows, heads, relative, onDrill }: RowsChartProps) {
  const holder = useRef<HTMLDivElement>(null);
  const { width, measure } = useChartBox(holder);
  // Show all holds for the answer it was asked on.
  const [allFor, setAllFor] = useState<string | null>(null);
  const all = allFor === rows.address;
  const layout = width > 0 && measure !== null ? layOut(rows, { width, relative, all, measure, names: heads.names }) : null;
  const cross = useRef<SVGGElement>(null);
  const time = timeWords(readState(stateOf(rows.address)).time, useViewWords());
  const tip = useRef<HTMLDivElement>(null);
  const pointer = useChartPointer(tip, (at) => {
    if (cross.current === null || layout === null || measure === null) return [];
    paintCross(cross.current, at === null ? [] : rowsCross(layout, at, measure));
    const hit = at === null ? null : rowsUnder(layout, at);
    return hit === null ? [] : rowsTip(rows, layout, hit, heads.names, time);
  });
  const drill =
    onDrill === undefined
      ? undefined
      : (index: number) => {
          pointer.leave();
          onDrill(index);
        };
  return (
    <>
      <Legend legend={legendOf(rows, heads.names)} />
      <div ref={holder} className="bars">
        {layout !== null && (
          <>
            <Headings layout={layout} heads={heads} />
            {layout.rows.length === 0 ? (
              <div className="empty" data-testid="dashboard.empty">
                Nothing in this scope
              </div>
            ) : (
              <Plot layout={layout} onDrill={drill} surface={pointer.surface} cross={cross} />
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

interface PlotProps {
  layout: Layout;
  onDrill: RowsChartProps['onDrill'];
  surface: ReturnType<typeof useChartPointer>['surface'];
  /** The crosshair's node, rendered empty. */
  cross: RefObject<SVGGElement | null>;
}

function Plot({ layout, onDrill, surface, cross }: PlotProps) {
  const { all } = layout;
  const press = (index: number) => ({
    role: 'button',
    tabIndex: 0,
    onClick: () => onDrill!(index),
    onKeyDown: (event: KeyboardEvent) => {
      if (event.key !== 'Enter' && event.key !== ' ') return;
      event.preventDefault();
      onDrill!(index);
    },
  });
  return (
    <svg width={layout.width} height={layout.height} className="chart rowschart" {...surface} data-testid="dashboard.rows">
      {layout.rules.map((x) => (
        <line key={x} x1={x} x2={x} y1={0} y2={layout.height - 2} className="grid" />
      ))}
      <g className="allrow" data-testid="dashboard.all">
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
          className={cn('row', row.marked && 'marked', onDrill !== undefined && 'drill')}
          aria-label={onDrill === undefined ? undefined : row.whole}
          {...(onDrill === undefined ? {} : press(index))}
          data-key={row.key}
          data-testid="dashboard.row"
        >
          <rect x={0} y={row.y} width={layout.width} height={layout.rowHeight - 2} rx={4} className="bg" />
          <text x={6} y={row.first} className="lab" data-testid="dashboard.row.label">
            {row.label}
          </text>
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
                <rect key={part} x={segment.x} y={row.barY} width={segment.width} height={layout.barHeight} className="bseg" style={{ fill: segment.fill }} />
              ))}
              {cell.mark !== null && <rect x={cell.mark.x} y={row.barY + layout.barHeight + 1} width={cell.mark.width} height={2.5} className="markline" />}
              <text x={cell.text.x} y={row.barY + layout.barHeight / 2 + 4} className="muted" data-testid="dashboard.row.value">
                {cell.text.words}
              </text>
            </g>
          ))}
        </g>
      ))}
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
