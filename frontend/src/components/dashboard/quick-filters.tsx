/**
 * The quick filters' line, under the scope's (F162.6; the mockup's `scope.js`, `renderBadges` and
 * `removeBadge`): everyone's quick filters the catalogue offers, in the order they were made, each a
 * toggle in a chip's form, a diamond first where it marks, its name, its count and the amount of its
 * figure over what it keeps in the view's scope, both a task's answer, the last drawn until the next
 * arrive. A press turns one on, its chip joining the scope as it was made, filtering or marking, with
 * no chip shown; a second press turns it off; each a new entry (F160.4). One that is on narrows the
 * others' counts. One that counts nothing and is off is muted and takes no press. On hover its × lies
 * over its right end, which removes it for everyone, after the dialog's question. The quick filters
 * are everyone's: read again each time the line shows, as the new tab's panel reads its lists, and
 * their counts asked again once for the line's list where their answer lacks one it lists, which
 * another person made meanwhile. A pane's foot names one it makes (`QuickFilterName`), a dimension's
 * pane's or an each-item threshold's. `QuickFilters` and `QuickFilterName` read and write; what
 * stands is `QuickFiltersBody`'s and `QuickFilterNameBody`'s.
 */

import { useEffect, useRef, useState } from 'react';
import { keepPreviousData, useQuery } from '@tanstack/react-query';
import { Diamond, Trash2, X } from 'lucide-react';
import { ConfirmDialog } from '@/components/shared/dialog';
import { useSseContext } from '@/contexts/sse-context';
import { useFailureShown } from '@/hooks/use-dashboard-view';
import { useQuickFilterWrites } from '@/hooks/use-view-writes';
import type { Words } from '@/lib/dashboard/describe';
import { figure, whole } from '@/lib/dashboard/figures';
import { catalogueQuery, quickFilterCountsQuery, type QuickFilter, type QuickFilterCounts } from '@/lib/dashboard/queries';
import { chipDoes, chipText, chipWords, QUICK_FILTER_NAME_LENGTH, type LabelOf } from '@/lib/dashboard/scope';
import { chipKey, chipOf, countsKey, type Chip, type ViewState } from '@/lib/dashboard/state';
import { cn } from '@/lib/utils';

export interface QuickFiltersProps {
  state: ViewState;
  label: LabelOf;
  words: Words;
  /** The view moved to `state`, a new entry. */
  onState: (state: ViewState) => void;
}

export function QuickFilters(props: QuickFiltersProps) {
  const { state } = props;
  const held = useQuery({ ...catalogueQuery('stored'), staleTime: 0 }).data?.quick_filters;
  const { addEventListener, isConnected, requestId } = useSseContext();
  const counts = useQuery({ ...quickFilterCountsQuery(countsKey(state), addEventListener, isConnected ? requestId : null), placeholderData: keepPreviousData });
  useFailureShown(counts);
  const { remove } = useQuickFilterWrites();
  const offered = held?.filter((each) => each.offered) ?? [];
  // A quick filter another person made since the counts were read is not in their answer: the counts are asked again, once for the line's list.
  const listed = offered.map((each) => each.key).join(',');
  const answered = counts.isSuccess && !counts.isFetching && !counts.isPlaceholderData ? counts.data.quick_filters : null;
  const lacking = answered !== null && offered.some((each) => !answered.some((count) => count.key === each.key));
  const askedFor = useRef<string | null>(null);
  const readCounts = counts.refetch;
  useEffect(() => {
    if (!lacking || askedFor.current === listed) return;
    askedFor.current = listed;
    void readCounts();
  }, [lacking, listed, readCounts]);
  return (
    <QuickFiltersBody
      {...props}
      offered={offered}
      counts={counts.data?.quick_filters}
      changing={counts.isPlaceholderData}
      pending={remove.isPending}
      onRemove={(quickFilter, over) => remove.mutate(quickFilter, { onSettled: over })}
    />
  );
}

interface QuickFiltersBodyProps extends QuickFiltersProps {
  /** The quick filters the line lists, in the order they were made. */
  offered: readonly QuickFilter[];
  /** Each one's count and its figure's amount in the view's scope; none before the first answer. */
  counts: QuickFilterCounts['quick_filters'] | undefined;
  /** The counts are the last scope's, the next on their way. */
  changing: boolean;
  /** A remove is under way. */
  pending: boolean;
  /** Removes one for everyone, `over` called once the write has ended, well or not. */
  onRemove: (quickFilter: QuickFilter, over: () => void) => void;
}

/** The line on what is read of it, and the dialog its × asks in; nothing where none is offered. */
export function QuickFiltersBody({ state, label, words, onState, offered, counts, changing, pending, onRemove }: QuickFiltersBodyProps) {
  const [removing, setRemoving] = useState<QuickFilter | null>(null);
  if (offered.length === 0) return null;
  const counted = new Map(counts?.map((each) => [each.key, each]));
  const formatOf = (amount: string) => words.measures?.figures?.find((each) => each.key === amount)?.format;
  const toggle = (key: string, on: boolean) =>
    onState({ ...state, quickFilters: on ? state.quickFilters.filter((each) => each !== key) : [...state.quickFilters, key], selected: null });
  return (
    <div className={cn('dash-line dash-quick-line', changing && 'changing')} role="group" aria-label="Quick filters" aria-busy={changing} data-testid="dashboard.quick-filters">
      {offered.map((quickFilter) => {
        const on = state.quickFilters.includes(quickFilter.key);
        const count = counted.get(quickFilter.key);
        const idle = !on && count?.count === 0;
        const format = quickFilter.amount === null ? undefined : formatOf(quickFilter.amount);
        const chip = { ...chipOf(quickFilter.condition), marked: quickFilter.marks };
        const title = `${quickFilter.note ?? chipText(chipWords(chip, label, words))}\n${chipDoes(chip)}`;
        return (
          <span key={quickFilter.id} className={cn('dash-chip dash-quick', on && 'on', idle && 'idle')} data-key={quickFilter.key} data-testid="dashboard.quick-filter">
            <button
              type="button"
              className="main"
              title={title}
              aria-pressed={on}
              aria-disabled={idle || undefined}
              onClick={() => {
                if (!idle) toggle(quickFilter.key, on);
              }}
              data-testid="dashboard.quick-filter.toggle"
            >
              {quickFilter.marks && <Diamond className="icon" aria-label="Marks" />}
              <span className="l" data-testid="dashboard.quick-filter.label">
                {quickFilter.label}
              </span>
              <span className="n" data-testid="dashboard.quick-filter.count">
                {whole(count?.count ?? null)}
              </span>
              {format !== undefined && count?.amount != null && (
                <span className="amt" data-testid="dashboard.quick-filter.amount">
                  {figure(format, count.amount)}
                </span>
              )}
            </button>
            <button
              type="button"
              className="x"
              title="Remove this quick filter, for everyone"
              aria-label={`Remove the quick filter ${quickFilter.label}`}
              onClick={() => setRemoving(quickFilter)}
              data-testid="dashboard.quick-filter.remove"
            >
              <X className="icon" aria-hidden="true" />
            </button>
          </span>
        );
      })}
      {removing !== null && (
        <ConfirmDialog
          title={`Remove the quick filter "${removing.label}"?`}
          lines={['It is removed for everyone.']}
          note="A view that has it on, here or saved, shows without it."
          act={{ label: 'Remove quick filter', icon: Trash2 }}
          pending={pending}
          onConfirm={() => onRemove(removing, () => setRemoving(null))}
          onCancel={() => setRemoving(null)}
          testId="dashboard.quick-filter.remove-dialog"
        />
      )}
    </div>
  );
}

export interface QuickFilterNameProps {
  name: string;
  /** Whether the pane has a chip to keep. */
  ready: boolean;
  chip: () => Chip;
  onName: (name: string) => void;
  /** Esc: the foot again, the pane staying open. */
  onBack: () => void;
  onSaved: () => void;
}

/** The name's field, and the write it makes the quick filter with. */
export function QuickFilterName({ onSaved, ...field }: QuickFilterNameProps) {
  const { add } = useQuickFilterWrites();
  return <QuickFilterNameBody {...field} pending={add.isPending} onSave={(made) => add.mutate(made, { onSuccess: onSaved })} />;
}

interface QuickFilterNameBodyProps extends Omit<QuickFilterNameProps, 'onSaved'> {
  /** The write is under way. */
  pending: boolean;
  /** Makes the quick filter `label`, of a chip as a state writes it. */
  onSave: (made: { label: string; chip: string }) => void;
}

/** A pane's foot asking the quick filter's name, filled with its chip's words: Enter or Save makes it, of the chip as the pane has it then. */
export function QuickFilterNameBody({ name, ready, chip, onName, onBack, pending, onSave }: QuickFilterNameBodyProps) {
  const typed = name.trim();
  const save = () => {
    if (typed === '' || !ready || pending) return;
    onSave({ label: typed, chip: chipKey(chip()) });
  };
  return (
    <div className="row foot">
      <input
        type="text"
        className="field grow"
        value={name}
        maxLength={QUICK_FILTER_NAME_LENGTH}
        placeholder="The quick filter’s name"
        aria-label="The quick filter’s name"
        autoFocus
        onFocus={(event) => event.currentTarget.select()}
        onChange={(event) => onName(event.target.value)}
        onKeyDown={(event) => {
          if (event.key === 'Enter') save();
          else if (event.key === 'Escape') onBack();
        }}
        data-testid="dashboard.pane.quick-filter.name"
      />
      <button type="button" className="btn btn-primary btn-sm" disabled={typed === '' || !ready || pending} onClick={save} data-testid="dashboard.pane.quick-filter.save">
        Save
      </button>
    </div>
  );
}
