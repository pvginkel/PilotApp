/**
 * The view's scope, above its card (F162.3, F162.4; the mockup's `scope.js`, `renderDrill`,
 * `renderChips`, `filterPicker` and `valuePane`): in one line the drill path, then the chips, then
 * the filter picker.
 *
 * The drill path is one segmented bar: All first, then a segment per level of the drill stack, its
 * kind small and muted before what no level before it said (`pathWords`), the whole path its
 * title. A parent's press goes back to it with the By it had (`upTo`), All's clears the drill; the
 * last segment is where the view is, and no button.
 *
 * A chip: its kind's sign, a funnel where it filters and a diamond where it marks, which a press
 * flips; its words, which open its pane, a dimension's or a threshold's (`threshold-pane.tsx`), its
 * values cut before "n more" and every value in its tooltip, of a negated chip only "is not" marked
 * out; its ×. At most 300 px wide; the outliers' words open nothing.
 * The picker lists the parts and the attributes, no time: the time is the global toolbar's. A
 * dimension's pane lists its values in the view's scope without its own chips, each with its cost
 * and its rows, searched by the server; the values picked, Is or Is not, a filter or a mark. Each
 * change is a new entry (F160.4). Under the line the quick filters' (`quick-filters.tsx`, F162.6); a
 * pane's foot keeps the chip as the pane has it as a quick filter under a name, for everyone, no chip
 * joining the scope. A measure's own filter (`FilterPicker` with `forMeasure`, a custom ratio's side)
 * is picked in the same pane, Is or Is not, with no mark and no quick filter, its dimensions those
 * that reach the measure's fact. What reads for itself draws nothing of its own: `Scope`,
 * `FilterPicker` and `ValuePane` hand what stands, `ScopeBody`, `FilterPickerBody` and
 * `ValuePaneBody`, what they read and the parts within it that read or write.
 */

import { Fragment, useEffect, useRef, useState, type ComponentType, type ReactNode } from 'react';
import { keepPreviousData, useQuery, useQueryClient } from '@tanstack/react-query';
import { Diamond, Filter, Plus, X } from 'lucide-react';
import { Popover } from '@/components/shared/popover';
import { useFailureShown } from '@/hooks/use-dashboard-view';
import { useDimensionsAgain, useWordsAgain } from '@/hooks/use-view-words';
import { dimensionLabel, type Words } from '@/lib/dashboard/describe';
import { figure, whole } from '@/lib/dashboard/figures';
import { knowLabel, valuesQuery, valueText, type Values } from '@/lib/dashboard/queries';
import { chipDoes, chipText, chipWords, pathWords, quickFilterName, unchipped, upTo, type LabelOf } from '@/lib/dashboard/scope';
import { scopeKey, type Chip, type ViewState } from '@/lib/dashboard/state';
import { cn } from '@/lib/utils';
import { useDebouncedValue } from '@/lib/utils/debounce';
import { cssPx } from '@/lib/zoom';
import { QuickFilterName, QuickFilters, type QuickFilterNameProps, type QuickFiltersProps } from './quick-filters';
import { Segmented } from './segmented';
import { ThresholdPane, type ThresholdPaneProps } from './threshold-pane';

type Pin = Extract<Chip, { kind: 'pin' }>;

/** What the filter picker lists, in its groups. */
const GROUPS = [
  ['part', 'Parts'],
  ['attribute', 'Attributes'],
] as const;

/**
 * A pane dropped from the scope's line kept inside the main area, 12px short of its right edge,
 * where the main area would otherwise scroll sideways to show it.
 */
function keepInside(body: HTMLElement): void {
  const pop = body.parentElement!;
  const main = pop.closest('.dash-main')!;
  const over = cssPx(pop.getBoundingClientRect().right - main.getBoundingClientRect().left) - (main.clientWidth - 12);
  if (over > 0) pop.style.left = `${-over}px`;
}

interface ScopeProps {
  state: ViewState;
  label: LabelOf;
  words: Words;
  /** The view moved to `state`, a new entry. */
  onState: (state: ViewState) => void;
}

export function Scope(props: ScopeProps) {
  return <ScopeBody {...props} pane={ValuePane} threshold={ThresholdPane} picker={FilterPicker} quickFilters={QuickFilters} />;
}

/** The panes a chip's words open, each of which reads for itself. */
interface ChipPanes {
  /** A dimension's values. */
  pane: ComponentType<PaneProps>;
  /** A measure's threshold. */
  threshold: ComponentType<ThresholdPaneProps>;
}

interface ScopeBodyProps extends ScopeProps, ChipPanes {
  /** What + Filter opens. */
  picker: ComponentType<PickerProps>;
  /** The quick filters' line, under the scope's. */
  quickFilters: ComponentType<QuickFiltersProps>;
}

/** The scope's line and what each press on it makes of the view, over the quick filters' line. */
export function ScopeBody({ state, label, words, onState, pane, threshold, picker, quickFilters: QuickLine }: ScopeBodyProps) {
  // What a pane's values are read in.
  const scope = scopeKey(state);
  const { chips } = state;
  const replaced = (index: number, chip: Chip) => chips.map((each, at) => (at === index ? chip : each));
  return (
    <section className="dash-scope" aria-label="Scope" data-testid="dashboard.scope">
      <div className="dash-line">
        <DrillPath state={state} label={label} words={words} onUp={(index) => onState(upTo(state, index, words.dimensions))} />
        {chips.map((chip, index) => (
          <ChipView
            key={index}
            chip={chip}
            scope={scope}
            label={label}
            words={words}
            onFlip={() => onState({ ...state, chips: replaced(index, { ...chip, marked: !chip.marked }) })}
            onApply={(next) => onState({ ...state, chips: replaced(index, next), selected: null })}
            onRemove={() => onState(unchipped(state, index))}
            pane={pane}
            threshold={threshold}
          />
        ))}
        <AddFilter scope={scope} label={label} words={words} onAdd={(chip) => onState({ ...state, chips: [...chips, chip], selected: null })} picker={picker} />
      </div>
      <QuickLine state={state} label={label} words={words} onState={onState} />
    </section>
  );
}

function DrillPath({ state, label, words, onUp }: { state: ViewState; label: LabelOf; words: Words; onUp: (index: number) => void }) {
  const { levels } = state;
  const labels = levels.map((level) => label(level.dimension, level.value));
  const said = pathWords(labels);
  const kinds = levels.map((level) => dimensionLabel(words.dimensions, level.dimension));
  const segment = (index: number, content: ReactNode) => {
    const here = index === levels.length - 1;
    const className = cn('crumb', index < 0 && 'all', here ? 'here' : 'up');
    return here ? (
      <span className={className} aria-current="location" data-testid="dashboard.path.segment">
        {content}
      </span>
    ) : (
      <button type="button" className={className} onClick={() => onUp(index)} data-testid="dashboard.path.segment">
        {content}
      </button>
    );
  };
  return (
    <nav className="dash-path" aria-label="Drill path" title={['All', ...labels.map((each, index) => `${kinds[index]} ${each}`)].join(' › ')} data-testid="dashboard.path">
      {segment(-1, 'All')}
      {levels.map((_, index) => (
        <Fragment key={index}>
          <svg className="crumb-sep" viewBox="0 0 9 28" preserveAspectRatio="none" aria-hidden="true">
            <path d="M0.5 0 L8.5 14 L0.5 28" vectorEffect="non-scaling-stroke" />
          </svg>
          {segment(
            index,
            <>
              <span className="k" data-testid="dashboard.path.kind">
                {kinds[index]}
              </span>
              <span className="v" data-testid="dashboard.path.value">
                {said[index]}
              </span>
            </>,
          )}
        </Fragment>
      ))}
    </nav>
  );
}

interface ChipProps extends ChipPanes {
  chip: Chip;
  scope: string;
  label: LabelOf;
  words: Words;
  onFlip: () => void;
  onApply: (chip: Chip) => void;
  onRemove: () => void;
}

/** A chip of the scope's, its words opening its pane. */
export function ChipView({ chip, scope, label, words, onFlip, onApply, onRemove, pane: Pane, threshold: Threshold }: ChipProps) {
  const said = chipWords(chip, label, words);
  const flip = chip.marked ? 'Marks. Press to filter instead' : 'Filters. Press to mark instead: what it names is highlighted, nothing is filtered out';
  const title = `${said.all === null ? '' : `${said.all}\n`}${chipDoes(chip)}`;
  const text = (
    <>
      <span className="on">{said.on}</span>
      {said.not !== '' && (
        <span className="not" data-testid="dashboard.chip.not">
          {` ${said.not}`}
        </span>
      )}
      <span className="what">{said.what}</span>
      {said.more !== '' && <span className="more">, {said.more}</span>}
    </>
  );
  const body = (pane: { open: boolean; toggle: () => void } | null) => (
    <span className={cn('dash-chip', chip.marked ? 'mark' : 'filter')} data-kind={chip.kind} data-testid="dashboard.chip">
      <button type="button" className="kind" title={flip} aria-label={flip} onClick={onFlip} data-testid="dashboard.chip.kind">
        {chip.marked ? <Diamond className="icon" aria-hidden="true" /> : <Filter className="icon" aria-hidden="true" />}
      </button>
      {pane === null ? (
        <span className="lab" title={title} data-testid="dashboard.chip.words">
          {text}
        </span>
      ) : (
        <button type="button" className="lab" title={title} aria-haspopup="dialog" aria-expanded={pane.open} onClick={pane.toggle} data-testid="dashboard.chip.words">
          {text}
        </button>
      )}
      <button type="button" className="x" title="Remove" aria-label={`Remove the filter ${chipText(said)}`} onClick={onRemove} data-testid="dashboard.chip.remove">
        <X className="icon" aria-hidden="true" />
      </button>
    </span>
  );
  if (chip.kind === 'outliers') return body(null);
  return (
    <Popover label={chipText(said)} anchorClassName="dash-chip-anchor" className="dash-pane-pop" testId="dashboard.chip.pane" trigger={body} onOpened={keepInside}>
      {(close) => {
        const done = (next: Chip) => {
          close();
          onApply(next);
        };
        const removed = () => {
          close();
          onRemove();
        };
        return chip.kind === 'pin' ? (
          <Pane dimension={chip.dimension} chip={chip} scope={scope} label={label} words={words} onDone={done} onClose={close} onRemove={removed} />
        ) : (
          <Threshold measure={chip.measure} chip={chip} words={words} onDone={done} onClose={close} onRemove={removed} />
        );
      }}
    </Popover>
  );
}

interface AddFilterProps extends Pick<PickerProps, 'scope' | 'label' | 'words' | 'onAdd'> {
  picker: ComponentType<PickerProps>;
}

function AddFilter({ scope, label, words, onAdd, picker: Picker }: AddFilterProps) {
  return (
    <Popover
      label="Filter"
      anchorClassName="dash-chip-anchor"
      className="dash-pane-pop"
      testId="dashboard.filter"
      onOpened={keepInside}
      trigger={({ open, toggle }) => (
        <button type="button" className="btn btn-ghost btn-sm dash-add" aria-haspopup="dialog" aria-expanded={open} onClick={toggle} title="Filter or mark by a part or an attribute" data-testid="dashboard.add-filter">
          <Plus className="icon" aria-hidden="true" />
          Filter
        </button>
      )}
    >
      {(close) => (
        <Picker
          scope={scope}
          label={label}
          words={words}
          onAdd={(chip) => {
            close();
            onAdd(chip);
          }}
          onClose={close}
        />
      )}
    </Popover>
  );
}

export interface PickerProps {
  scope: string;
  label: LabelOf;
  words: Words;
  onAdd: (chip: Pin) => void;
  onClose: () => void;
  /** A measure's own filter, on a figure of this fact: the dimensions that reach it, Is or Is not alone. */
  forMeasure?: string;
}

/** The filter picker, the pane it opens one that reads its values. */
export function FilterPicker(props: PickerProps) {
  useDimensionsAgain();
  return <FilterPickerBody {...props} pane={ValuePane} />;
}

/** The parts and the attributes, a press on one opening its pane in the picker's place. */
export function FilterPickerBody({ scope, label, words, onAdd, onClose, forMeasure, pane: Pane }: PickerProps & Pick<ChipPanes, 'pane'>) {
  const dimensions = words.dimensions?.dimensions;
  const [picked, setPicked] = useState<string | null>(null);
  if (picked !== null) return <Pane dimension={picked} chip={null} scope={scope} label={label} words={words} onDone={onAdd} onClose={onClose} forMeasure={forMeasure !== undefined} />;
  if (dimensions == null) return <p className="empty dash-pane-wait">Loading the dimensions…</p>;
  return (
    <div className="dash-picker" data-testid="dashboard.filter.picker">
      {GROUPS.map(([group, heading]) => (
        <div key={group} role="group" aria-label={heading}>
          <div className="menu-head">{heading}</div>
          {dimensions
            .filter((dimension) => dimension.group === group && (forMeasure === undefined || dimension.facts.includes(forMeasure)))
            .map((dimension) => (
              <button key={dimension.key} type="button" className="menu-item" title={dimension.line} onClick={() => setPicked(dimension.key)} data-testid="dashboard.filter.dimension">
                {dimension.label}
              </button>
            ))}
        </div>
      ))}
    </div>
  );
}

interface PaneProps {
  dimension: string;
  /** The chip the pane edits; none for a new one. */
  chip: Pin | null;
  scope: string;
  label: LabelOf;
  words: Words;
  onDone: (chip: Pin) => void;
  /** The pane closed, its chip kept as a quick filter. */
  onClose: () => void;
  /** A chip that is edited is removed. */
  onRemove?: () => void;
  /** A measure's own filter: no mark, no quick filter. */
  forMeasure?: boolean;
}

/** A dimension's pane on its values, read as its search is typed. */
function ValuePane({ scope, ...pane }: PaneProps) {
  const { dimension } = pane;
  useWordsAgain();
  const queryClient = useQueryClient();
  const [search, setSearch] = useState('');
  const asked = useDebouncedValue(search.trim(), 250);
  const values = useQuery({ ...valuesQuery(scope, dimension, asked), placeholderData: keepPreviousData });
  useFailureShown(values);
  return (
    <ValuePaneBody
      {...pane}
      search={search}
      onSearch={setSearch}
      values={values.data}
      changing={values.isPlaceholderData}
      failed={values.isError}
      onTold={(value, label) => knowLabel(queryClient, dimension, value, label)}
      nameField={QuickFilterName}
    />
  );
}

interface PaneBodyProps extends Omit<PaneProps, 'scope'> {
  /** What is typed in the search. */
  search: string;
  onSearch: (search: string) => void;
  /** The values that the search keeps, and how many it keeps in all; none before the first answer. */
  values: Pick<Values, 'values' | 'total'> | undefined;
  /** The values are the last search's, the next on their way. */
  changing: boolean;
  /** The values did not come. */
  failed: boolean;
  /** Told the label the pane lists a value under, as a chip is made of it: the view need not look it up. */
  onTold: (value: string, label: string | null) => void;
  /** Asks the quick filter's name, in the foot's place, and makes it. */
  nameField: ComponentType<QuickFilterNameProps>;
}

/** A dimension's values in the view's scope, those picked checked; Is or Is not; a filter or a mark. */
export function ValuePaneBody({ dimension, chip, label, words, onDone, onClose, onRemove, forMeasure = false, search, onSearch, values, changing, failed, onTold, nameField: NameField }: PaneBodyProps) {
  const about = words.dimensions?.dimensions?.find((each) => each.key === dimension);
  const name = about?.label ?? dimension;
  // Focused once the pane stands where it is shown, so that nothing scrolls to it before.
  const field = useRef<HTMLInputElement>(null);
  useEffect(() => field.current!.focus({ preventScroll: true }), []);
  const [picked, setPicked] = useState<readonly (string | null)[]>(chip?.values ?? []);
  const [negated, setNegated] = useState(chip?.negated ?? false);
  const [marked, setMarked] = useState(chip?.marked ?? false);
  const listed = values?.values ?? [];
  const pick = (value: string | null) => setPicked((was) => (was.includes(value) ? was.filter((each) => each !== value) : [...was, value]));
  // The quick filter's name while it is asked, the foot's place; none, the foot.
  const [naming, setNaming] = useState<string | null>(null);
  /** The chip as the pane has it, those of its values listed first in the list's order. */
  const built = (): Pin => {
    const shown = listed.map((each) => valueText(each.key)).filter((value) => picked.includes(value));
    for (const each of listed) {
      const value = valueText(each.key);
      if (value !== null && picked.includes(value)) onTold(value, each.label);
    }
    return { kind: 'pin', dimension, values: [...shown, ...picked.filter((value) => !shown.includes(value))], negated, marked };
  };
  const done = () => {
    if (picked.length > 0) onDone(built());
  };
  /** A value's words: as the pane lists it, else as the view names it. */
  const named: LabelOf = (of, value) => {
    const each = listed.find((one) => valueText(one.key) === value);
    return each === undefined ? label(of, value) : (each.label ?? label(of, value));
  };
  const total = values?.total ?? 0;
  return (
    <div className="dash-valuepane" data-testid="dashboard.pane">
      <div className="menu-head" title={about?.line}>
        {name}
      </div>
      <input
        ref={field}
        type="search"
        className="field"
        value={search}
        placeholder={`Search ${name}`}
        aria-label={`Search ${name}`}
        autoComplete="off"
        spellCheck={false}
        onChange={(event) => onSearch(event.target.value)}
        onKeyDown={(event) => {
          // The shell's keys pass over Esc in a text field: what is typed is cleared, then the pane closes.
          if (event.key !== 'Escape') return;
          event.preventDefault();
          if (search === '') onClose();
          else onSearch('');
        }}
        data-testid="dashboard.pane.search"
      />
      <div className={cn('dash-values', changing && 'changing')} data-testid="dashboard.pane.values">
        {values === undefined ? (
          <p className="empty">{failed ? 'The values did not come.' : 'Loading the values…'}</p>
        ) : listed.length === 0 ? (
          <p className="empty">No value in this scope</p>
        ) : (
          listed.map((each) => {
            const value = valueText(each.key);
            return (
              <label key={value ?? '~'} className="dash-val" data-testid="dashboard.pane.value">
                <input type="checkbox" checked={picked.includes(value)} onChange={() => pick(value)} />
                <span className="l" data-testid="dashboard.pane.value.label">
                  {named(dimension, value)}
                </span>
                <span className="a" data-testid="dashboard.pane.value.amount">
                  {each.cost === null ? whole(each.count) : `${figure('usd', each.cost)} · ${whole(each.count)}`}
                </span>
              </label>
            );
          })
        )}
      </div>
      {total > listed.length && (
        <p className="note" data-testid="dashboard.pane.cut">
          The first {whole(listed.length)} of {whole(total)}: a search finds the others
        </p>
      )}
      <div className="row">
        <Segmented
          label="Is or is not"
          value={negated}
          onChange={setNegated}
          options={[
            { value: false, label: 'Is', testId: 'dashboard.pane.is' },
            { value: true, label: 'Is not', testId: 'dashboard.pane.is-not' },
          ]}
        />
        {!forMeasure && (
          <Segmented
            label="Filter or mark"
            value={marked}
            onChange={setMarked}
            options={[
              {
                value: false,
                label: (
                  <>
                    <Filter className="icon" aria-hidden="true" />
                    Filter
                  </>
                ),
                testId: 'dashboard.pane.filter',
              },
              {
                value: true,
                label: (
                  <>
                    <Diamond className="icon" aria-hidden="true" />
                    Mark
                  </>
                ),
                testId: 'dashboard.pane.mark',
              },
            ]}
          />
        )}
      </div>
      {naming === null ? (
        <div className="row foot">
          <button type="button" className="btn btn-primary btn-sm" disabled={picked.length === 0} onClick={done} data-testid="dashboard.pane.apply">
            {chip === null ? 'Add' : 'Apply'}
          </button>
          {!forMeasure && (
            <button
              type="button"
              className="btn btn-sm"
              disabled={picked.length === 0}
              onClick={() => setNaming(quickFilterName(chipText(chipWords(built(), named, words))))}
              title="Keep it as a quick filter, for everyone: a press on it turns it on, with no chip added"
              data-testid="dashboard.pane.quick-filter"
            >
              Add as quick filter
            </button>
          )}
          {onRemove !== undefined && (
            <>
              <span className="grow" />
              <button type="button" className="btn btn-sm" onClick={onRemove} data-testid="dashboard.pane.remove">
                Remove
              </button>
            </>
          )}
        </div>
      ) : (
        <NameField name={naming} ready={picked.length > 0} chip={built} onName={setNaming} onBack={() => setNaming(null)} onSaved={onClose} />
      )}
    </div>
  );
}
