/**
 * The Table presentation (F163.3; the mockup's `table.js`, `renderTable`): the By's rows as a table
 * in the card, under the All row, its columns `table.ts`'s; a row's name and, where the By's values
 * have one, its time under it in the engine's zone; a marked row on the marks' tint, a diamond
 * before its name; each row's share of All with a bar against the largest's. A measure's heading
 * is its figure's column's (`measure-heads.tsx`), its slot the figure's and its n's. It scrolls both ways
 * inside the card, its headings in sight above the rows. The first 1,000 rows are drawn; Copy and
 * CSV take them all. A press on a row opens the drawer on the items behind it, one on the All row on all
 * of them, each row's name a button that does the same; the row whose items the drawer lists is tinted.
 */

import type { Ref } from 'react';
import { dayTime } from '@/lib/dashboard/dates';
import { valueName, type Words } from '@/lib/dashboard/describe';
import { whole } from '@/lib/dashboard/figures';
import { valueText } from '@/lib/dashboard/queries';
import { SHOW_ALL, type Rows } from '@/lib/dashboard/rows-layout';
import { columnsOf, type Column } from '@/lib/dashboard/table';
import { cn } from '@/lib/utils';
import type { Heads } from '@/hooks/use-measure-heads';
import { MeasureHead } from './measure-heads';

/** The widest share's bar, in pixels. */
const BAR = 40;

interface RowsTableProps {
  rows: Rows;
  heads: Heads;
  words: Words;
  /** Opens the drawer on the items of a row, or of all with none; none while the rows drawn are not the view's. */
  onItems: ((row: Rows['rows'][number] | null) => void) | undefined;
  /** The box that scrolls, whose scroll the tab keeps. */
  scrollRef: Ref<HTMLDivElement>;
}

export function RowsTable({ rows, heads, words, onItems, scrollRef }: RowsTableProps) {
  const columns = columnsOf(rows, heads.names);
  const listed = heads.state.drawer ? heads.state.selected : null;
  const shown = rows.rows.slice(0, SHOW_ALL);
  const share = columns.find((column) => column.kind === 'share');
  const widest = share === undefined ? 0 : Math.max(...shown.map((row) => share.value(row) ?? 0), 1e-9);
  const cells = (line: Rows['all'], all: boolean) =>
    columns.map((column: Column, index) => {
      const value = column.value(line);
      return (
        <td key={index} className={cn('num', column.kind === 'n' && 'nn', column.kind === 'split' && 'sp')} data-testid="dashboard.table.cell">
          {column.words(value)}
          {column.kind === 'share' && !all && <span className="share" style={{ width: Math.round(((value ?? 0) / widest) * BAR) }} />}
        </td>
      );
    });
  return (
    <>
      <div ref={scrollRef} className="dash-tablewrap" data-testid="dashboard.table">
        <table className="dash-table">
          <thead>
            <tr>
              <th className="lab" data-testid="dashboard.heads.by">
                {rows.by.label}
              </th>
              {columns.map((column, index) =>
                column.kind === 'measure' ? (
                  <th key={index} className="num" data-slot={column.slot}>
                    <MeasureHead heads={heads} words={words} j={column.slot!} />
                  </th>
                ) : (
                  <th
                    key={index}
                    className={cn('num', column.kind === 'n' && 'nn', column.kind === 'split' && 'sp')}
                    title={column.title ?? undefined}
                    data-slot={column.slot ?? undefined}
                    data-testid="dashboard.table.head"
                  >
                    {column.swatch !== null && <span className="sw" style={{ background: column.swatch }} />}
                    {column.label}
                  </th>
                ),
              )}
            </tr>
          </thead>
          {shown.length > 0 && (
            <tbody>
              <tr className={cn('allrow', onItems !== undefined && 'press')} onClick={onItems && (() => onItems(null))} data-testid="dashboard.table.all">
                <td className="lab">
                  <button type="button" className="t">
                    All · {whole(rows.total_rows)}
                  </button>
                </td>
                {cells(rows.all, true)}
              </tr>
              {shown.map((row, index) => (
                <tr
                  key={index}
                  className={cn(row.marked && 'marked', onItems !== undefined && 'press', listed !== null && listed.value === valueText(row.key) && 'sel')}
                  onClick={onItems && (() => onItems(row))}
                  data-key={row.key === null ? '~' : String(row.key)}
                  data-testid="dashboard.table.row"
                >
                  <td className="lab">
                    <button type="button" className="t" data-testid="dashboard.table.row.label">
                      {`${row.marked ? '◇ ' : ''}${valueName(rows.by.key, row, rows.zone)}`}
                    </button>
                    {row.at !== null && (
                      <div className="at" data-testid="dashboard.table.row.at">
                        {dayTime(row.at, rows.zone)}
                      </div>
                    )}
                  </td>
                  {cells(row, false)}
                </tr>
              ))}
            </tbody>
          )}
        </table>
        {shown.length === 0 && (
          <div className="empty" data-testid="dashboard.empty">
            Nothing in this scope
          </div>
        )}
      </div>
      {rows.rows.length > shown.length && (
        <div className="showall" data-testid="dashboard.cut">
          The first {whole(shown.length)} of {whole(rows.rows.length)} rows, in this order; Copy and CSV take them all
        </div>
      )}
    </>
  );
}
