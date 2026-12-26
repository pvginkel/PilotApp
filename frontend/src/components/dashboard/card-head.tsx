/**
 * The view's card's head, its toolbar (F163.1; the mockup's `view.js`, `renderView`, and `by.js`):
 * By and the presentation at the left; at the right + Measure (`measure-heads.tsx`), Color, Relative,
 * Options (`options.tsx`), with a table its Copy and CSV, and Items, which opens the drawer and closes
 * it, these each an icon named by its tooltip.
 *
 * By names the By at hand and opens its list (`head.ts`): the parts and the attributes, each with
 * its count of values in the view's scope, asked as the list opens and each shown as it arrives
 * (`use-by-counts.ts`); those with one value or none behind "n hidden", which unfolds them muted; a
 * search; a star on hover, the person's favorite rising to Favorites at the top. Color names the
 * color at hand and opens By's list with no counts and none hidden, None and Token kind under a rule
 * after it. Each list scrolls in its popover's one scrollbar, its search standing above. The
 * presentation is one segmented control, Rows, In order where the By has an order, Over time and
 * Table (`presentations`), and over time its grain stands beside it, smaller, the By then dimmed, as
 * it plays no part in what is drawn; a view in lanes, drawn as rows until its slice draws it, has
 * none pressed. After them stand the tools of the chart's window, where the one drawn has one
 * (`window-tools.tsx`). Relative is greyed while the table is drawn, which shows the figures as they
 * are, and Options where the chart has nothing to choose. A By, a presentation, a grain or a color
 * picked is a new entry, Relative and Items, a look, the entry in place (F160.4).
 *
 * `CardHeadFrame` draws the head around what reads and writes for itself, which `CardHead` gives it:
 * + Measure, and By's list and Color's, each read as it opens (`ByPanel`, `ColorPanel`) and drawn from
 * what came (`ByList`, `ColorList`).
 */

import { useEffect, useRef, useState, type ReactNode } from 'react';
import { useQuery } from '@tanstack/react-query';
import { ChevronDown, Download, PanelRight, Star } from 'lucide-react';
import { CopyButton } from '@/components/shared/copy-button';
import { Popover } from '@/components/shared/popover';
import { useByCounts } from '@/hooks/use-by-counts';
import { useFailureShown } from '@/hooks/use-dashboard-view';
import { useDimensionsAgain } from '@/hooks/use-view-words';
import { useFavouriteWrites } from '@/hooks/use-view-writes';
import { dimensionLabel, type Words } from '@/lib/dashboard/describe';
import { whole } from '@/lib/dashboard/figures';
import { byList, byPicked, colored, colorList, colorWords, grained, grainsOverTime, presentations, presented, type Group } from '@/lib/dashboard/head';
import { measureNames } from '@/lib/dashboard/measures';
import { favouritesQuery } from '@/lib/dashboard/queries';
import type { Rows } from '@/lib/dashboard/rows-layout';
import type { ViewState } from '@/lib/dashboard/state';
import { tableText } from '@/lib/dashboard/table';
import { cn } from '@/lib/utils';
import { AddMeasure } from './measure-heads';
import { Options } from './options';
import { Segmented } from './segmented';

interface CardHeadProps {
  state: ViewState;
  /** The rows drawn, which Copy and CSV take; none before the first, and while a series is drawn. */
  rows: Rows | undefined;
  words: Words;
  /** The tools of the window of the chart drawn; none where it has none. */
  tools: ReactNode;
  /** The parts of Options that the chart drawn brings; none where it has nothing to choose. */
  options: ReactNode;
  /** The drawer opened, or closed. */
  onItems: () => void;
  /** The view moved to `state`: a new entry, or the entry in place where `replace`. */
  onState: (state: ViewState, replace?: boolean) => void;
}

export function CardHead(props: CardHeadProps) {
  const { state, words, onState } = props;
  return (
    <CardHeadFrame
      {...props}
      addMeasure={<AddMeasure state={state} words={words} onState={onState} />}
      byPanel={(panel) => <ByPanel {...panel} />}
      colorPanel={(panel) => <ColorPanel {...panel} />}
    />
  );
}

interface CardHeadFrameProps extends CardHeadProps {
  /** + Measure. */
  addMeasure: ReactNode;
  /** By's list and Color's, each in the popover of its button. */
  byPanel: (panel: PanelProps) => ReactNode;
  colorPanel: (panel: PanelProps) => ReactNode;
}

/** The head's one line, around + Measure and the two lists. */
export function CardHeadFrame({ state, rows, words, tools, options, addMeasure, byPanel, colorPanel, onItems, onState }: CardHeadFrameProps) {
  const { dimensions } = words;
  const table = state.presentation === 'table';
  const overTime = state.presentation === 'time';
  return (
    <div className="dash-cardbar" role="toolbar" aria-label="View" data-testid="dashboard.card.head">
      <div className="dash-cardbar-part">
        <Picker
          kind="By"
          words={dimensionLabel(dimensions, state.by)}
          title={overTime ? 'Over time draws the whole scope: the By is that of the other presentations' : dimensions?.dimensions?.find((dimension) => dimension.key === state.by)?.line}
          idle={overTime}
          testId="dashboard.by"
          panel={(close) =>
            byPanel({
              state,
              words,
              onPick: (key) => {
                close();
                if (key !== null && key !== state.by) onState(byPicked(state, key, dimensions));
              },
              onClose: close,
            })
          }
        />
        <Segmented<ViewState['presentation']>
          label="Presentation"
          value={state.presentation}
          onChange={(presentation) => {
            if (presentation !== state.presentation) onState(presented(state, presentation, dimensions));
          }}
          options={presentations(state, dimensions).map((choice) => ({ ...choice, testId: `dashboard.presentation.${choice.value}` }))}
        />
        {overTime && (
          <Segmented
            label="Grain"
            small
            value={state.axis}
            onChange={(grain) => {
              if (grain !== null && grain !== state.axis) onState(grained(state, grain));
            }}
            options={grainsOverTime(dimensions).map((choice) => ({ ...choice, testId: `dashboard.grain.${choice.value}` }))}
          />
        )}
      </div>
      {tools}
      <div className="dash-cardbar-part end">
        {addMeasure}
        <Picker
          kind="Color"
          words={colorWords(dimensions, state.color)}
          title="Split the bars by a part, an attribute or the token’s kind"
          end
          testId="dashboard.color"
          panel={(close) =>
            colorPanel({
              state,
              words,
              onPick: (key) => {
                close();
                if (key !== state.color) onState(colored(state, key));
              },
              onClose: close,
            })
          }
        />
        <button
          type="button"
          className={cn('btn btn-sm dash-toggle', state.relative && 'on', table && 'off')}
          aria-pressed={state.relative}
          aria-disabled={table || undefined}
          title={table ? 'Relative reads rows; the table shows the figures as they are' : 'Every figure as a multiple of the peers’ median of the same measure'}
          onClick={() => {
            if (!table) onState({ ...state, relative: !state.relative }, true);
          }}
          data-testid="dashboard.relative"
        >
          Relative
        </button>
        <Options>{options}</Options>
        {table && rows !== undefined && <TableTools rows={rows} words={words} />}
        <button
          type="button"
          className={cn('btn btn-sm btn-icon dash-toggle', state.drawer && 'on')}
          aria-label="Items"
          aria-pressed={state.drawer}
          title="Items"
          onClick={onItems}
          data-testid="dashboard.items"
        >
          <PanelRight className="icon" aria-hidden="true" />
        </button>
      </div>
    </div>
  );
}

interface PickerProps {
  /** What it picks, muted before the choice at hand. */
  kind: string;
  words: string;
  title: string | undefined;
  /** It plays no part in what is drawn: dimmed, it still opens. */
  idle?: boolean;
  /** It stands in the head's right group, its list dropping to the left. */
  end?: boolean;
  testId: string;
  panel: (close: () => void) => ReactNode;
}

/** A button that names what it picks and the choice at hand, its list in a popover. */
function Picker({ kind, words, title, idle = false, end = false, testId, panel }: PickerProps) {
  return (
    <Popover
      label={kind}
      className={cn('dash-list-pop', end && 'end')}
      testId={`${testId}.pop`}
      trigger={({ open, toggle }) => (
        <button type="button" className={cn('btn btn-sm dash-pick', idle && 'idle')} aria-haspopup="dialog" aria-expanded={open} title={title} onClick={toggle} data-testid={testId}>
          <span className="k">{kind}</span>
          <span data-testid={`${testId}.words`}>{words}</span>
          <ChevronDown className="chev" aria-hidden="true" />
        </button>
      )}
    >
      {panel}
    </Popover>
  );
}

interface PanelProps {
  state: ViewState;
  words: Words;
  onPick: (key: string | null) => void;
  onClose: () => void;
}

interface ListProps extends PanelProps {
  /** The person's favorites in the list, in the order starred. */
  favourites: readonly string[];
  /** A press on a dimension's star: a favorite from now on where `on`, else no longer one. */
  onStar: (dimension: string, on: boolean) => void;
}

/** The person's favorites in the list `menu`, read as it opens, and the star that writes one. */
function useStars(menu: 'by' | 'color'): Pick<ListProps, 'favourites' | 'onStar'> {
  const favourites = useQuery(favouritesQuery());
  useFailureShown(favourites);
  const { favour } = useFavouriteWrites();
  return { favourites: favourites.data?.[menu] ?? [], onStar: (dimension, on) => favour.mutate({ menu, dimension, on }) };
}

/** By's list, read as it opens. */
function ByPanel(panel: PanelProps) {
  useDimensionsAgain();
  const stars = useStars('by');
  return <ByList {...panel} {...stars} counts={useByCounts(panel.state)} />;
}

/** Color's list, read as it opens. */
function ColorPanel(panel: PanelProps) {
  useDimensionsAgain();
  return <ColorList {...panel} {...useStars('color')} />;
}

interface ByListProps extends ListProps {
  /** The counts of values in the view's scope come so far, by dimension. */
  counts: ReadonlyMap<string, number>;
}

export function ByList({ state, words: { dimensions }, favourites, counts, onPick, onStar, onClose }: ByListProps) {
  const [search, setSearch] = useState('');
  const [unfolded, setUnfolded] = useState(false);
  if (dimensions?.dimensions == null) return <p className="empty dash-pane-wait">Loading the dimensions…</p>;
  const { groups, hidden } = byList(dimensions, { by: state.by, favourites, counts, search, unfolded });
  return (
    <DimensionList
      testId="dashboard.by"
      searchLabel="Search the dimensions"
      search={search}
      onSearch={setSearch}
      groups={groups}
      onPick={onPick}
      onStar={onStar}
      onClose={onClose}
      more={
        hidden > 0 && (
          <button type="button" className="dash-dimmore" title="With one value or none in this scope" onClick={() => setUnfolded(true)} data-testid="dashboard.by.more">
            {whole(hidden)} hidden
          </button>
        )
      }
    />
  );
}

export function ColorList({ state, words: { dimensions }, favourites, onPick, onStar, onClose }: ListProps) {
  const [search, setSearch] = useState('');
  if (dimensions?.dimensions == null) return <p className="empty dash-pane-wait">Loading the dimensions…</p>;
  return (
    <DimensionList
      testId="dashboard.color"
      searchLabel="Search the colors"
      search={search}
      onSearch={setSearch}
      groups={colorList(dimensions, { color: state.color, favourites, search })}
      onPick={onPick}
      onStar={onStar}
      onClose={onClose}
    />
  );
}

interface DimensionListProps extends Pick<ListProps, 'onPick' | 'onStar'> {
  testId: string;
  searchLabel: string;
  search: string;
  onSearch: (search: string) => void;
  groups: Group[];
  /** Esc in the search with nothing typed: the list closed, as the search holds Esc from the page's keys. */
  onClose: () => void;
  /** What follows the groups. */
  more?: ReactNode;
}

/** A list of dimensions with its search and its stars, its groups as `head.ts` lists them; Esc in the search clears it, then closes the list. */
function DimensionList({ testId, searchLabel, search, onSearch, groups, onPick, onStar, onClose, more }: DimensionListProps) {
  // Focused once the list stands where it is shown, so that nothing scrolls to it before.
  const field = useRef<HTMLInputElement>(null);
  useEffect(() => field.current!.focus({ preventScroll: true }), []);
  return (
    <div className="dash-dimlist" data-testid={`${testId}.list`}>
      <input
        ref={field}
        type="search"
        className="field"
        value={search}
        placeholder="Search"
        aria-label={searchLabel}
        autoComplete="off"
        spellCheck={false}
        onChange={(event) => onSearch(event.target.value)}
        onKeyDown={(event) => {
          if (event.key !== 'Escape') return;
          event.preventDefault();
          if (search === '') onClose();
          else onSearch('');
        }}
        data-testid={`${testId}.search`}
      />
      {groups.length === 0 && <p className="empty">No dimension of that name</p>}
      {groups.map((group) => (
        <div key={group.heading ?? ''} role="group" aria-label={group.heading ?? undefined} className={cn('dash-dimgroup', group.heading === null && 'bare')} data-testid={`${testId}.group`}>
          {group.heading !== null && <div className="menu-head">{group.heading}</div>}
          {group.entries.map((entry) => {
            const act = entry.starred ? 'Remove from the favorites' : 'Add to the favorites';
            return (
              <div key={entry.key ?? ''} className={cn('dash-dimrow', entry.on && 'on', entry.muted && 'dim')} data-key={entry.key ?? '~'} data-testid={`${testId}.entry`}>
                <button type="button" className="menu-item" title={entry.line ?? undefined} aria-current={entry.on || undefined} onClick={() => onPick(entry.key)} data-testid={`${testId}.entry.pick`}>
                  <span className="t" data-testid={`${testId}.entry.label`}>
                    {entry.label}
                  </span>
                  {entry.count !== null && (
                    <span className="n" title={`${whole(entry.count)} ${entry.count === 1 ? 'value' : 'values'} in scope`} data-testid={`${testId}.entry.count`}>
                      {whole(entry.count)}
                    </span>
                  )}
                </button>
                {entry.stars && (
                  <button
                    type="button"
                    className={cn('star', entry.starred && 'on')}
                    aria-pressed={entry.starred}
                    title={act}
                    aria-label={`${act}: ${entry.label}`}
                    onClick={() => onStar(entry.key!, !entry.starred)}
                    data-testid={`${testId}.entry.star`}
                  >
                    <Star className="icon" aria-hidden="true" />
                  </button>
                )}
              </div>
            );
          })}
        </div>
      ))}
      {more}
    </div>
  );
}

/** The table's Copy and CSV: every row of the answer, tab-separated to the clipboard, comma-separated to a file. */
function TableTools({ rows, words }: { rows: Rows; words: Words }) {
  const names = measureNames(rows, words);
  const copied = tableText(rows, names, '\t');
  const download = () => {
    const url = URL.createObjectURL(new Blob([tableText(rows, names, ',')], { type: 'text/csv' }));
    const link = document.createElement('a');
    link.href = url;
    link.download = `dashboard-${rows.by.key}.csv`;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url));
  };
  const csv = 'Download the rows as a CSV file';
  return (
    <>
      <CopyButton content={copied} title="Copy the rows, tab-separated" noun="rows" testId="dashboard.copy" />
      <button type="button" className="btn btn-ghost btn-sm btn-icon" title={csv} aria-label={csv} onClick={download} data-testid="dashboard.csv">
        <Download className="icon" aria-hidden="true" />
      </button>
    </>
  );
}
