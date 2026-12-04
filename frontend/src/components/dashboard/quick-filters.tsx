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
 * pane's or an each-item threshold's.
 */

import { useEffect, useRef, useState } from 'react';
import { keepPreviousData, useQuery } from '@tanstack/react-query';
import { Diamond, Trash2, X } from 'lucide-react';
import { ConfirmDialog } from '@/components/shared/dialog';
import { useSseContext } from '@/contexts/sse-context';
import { useFailureShown } from '@/hooks/use-dashboard-view';
import { useViewWords } from '@/hooks/use-view-words';
import { useQuickFilterWrites } from '@/hooks/use-view-writes';
import { figure, whole } from '@/lib/dashboard/figures';
import { catalogueQuery, quickFilterCountsQuery, type QuickFilter } from '@/lib/dashboard/queries';
import { chipDoes, chipText, chipWords, QUICK_FILTER_NAME_LENGTH, type LabelOf } from '@/lib/dashboard/scope';
import { chipKey, chipOf, type Chip, type ViewState } from '@/lib/dashboard/state';
import { cn } from '@/lib/utils';

interface QuickFiltersProps {
  state: ViewState;
  /** The view's state without its look-only parts: what the counts are read in. */
  scope: string;
  label: LabelOf;
  /** The view moved to `state`, a new entry. */
  onState: (state: ViewState) => void;
}

export function QuickFilters({ state, scope, label, onState }: QuickFiltersProps) {
  const held = useQuery({ ...catalogueQuery('stored'), staleTime: 0 }).data?.quick_filters;
  const { addEventListener, isConnected, requestId } = useSseContext();
  const counts = useQuery({ ...quickFilterCountsQuery(scope, addEventListener, isConnected ? requestId : null), placeholderData: keepPreviousData });
  useFailureShown(counts);
  const words = useViewWords();
  const writes = useQuickFilterWrites();
  const [removing, setRemoving] = useState<QuickFilter | null>(null);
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
  if (offered.length === 0) return null;
  const counted = new Map(counts.data?.quick_filters.map((each) => [each.key, each]));
  const formatOf = (amount: string) => words.measures?.figures?.find((each) => each.key === amount)?.format;
  const toggle = (key: string, on: boolean) =>
    onState({ ...state, quickFilters: on ? state.quickFilters.filter((each) => each !== key) : [...state.quickFilters, key], selected: null });
  return (
    <div className={cn('dash-line dash-quick-line', counts.isPlaceholderData && 'changing')} role="group" aria-label="Quick filters" aria-busy={counts.isPlaceholderData} data-testid="dashboard.quick-filters">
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
          pending={writes.remove.isPending}
          onConfirm={() => writes.remove.mutate(removing, { onSettled: () => setRemoving(null) })}
          onCancel={() => setRemoving(null)}
          testId="dashboard.quick-filter.remove-dialog"
        />
      )}
    </div>
  );
}

interface QuickFilterNameProps {
  name: string;
  /** Whether the pane has a chip to keep. */
  ready: boolean;
  chip: () => Chip;
  onName: (name: string) => void;
  /** Esc: the foot again, the pane staying open. */
  onBack: () => void;
  onSaved: () => void;
}

/** A pane's foot asking the quick filter's name, filled with its chip's words: Enter or Save makes it, of the chip as the pane has it then. */
export function QuickFilterName({ name, ready, chip, onName, onBack, onSaved }: QuickFilterNameProps) {
  const { add } = useQuickFilterWrites();
  const typed = name.trim();
  const save = () => {
    if (typed === '' || !ready || add.isPending) return;
    add.mutate({ label: typed, chip: chipKey(chip()) }, { onSuccess: onSaved });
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
      <button type="button" className="btn btn-primary btn-sm" disabled={typed === '' || !ready || add.isPending} onClick={save} data-testid="dashboard.pane.quick-filter.save">
        Save
      </button>
    </div>
  );
}
