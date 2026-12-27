/** A view's scope over its card (scope.tsx), whole, by its parts: its panes and its quick filters' line in their places, on the values, the counts and the writes the test gives. */

import { useState, type ComponentProps, type ComponentType } from 'react';
import { vi } from 'vitest';
import type { Locator } from 'vitest/browser';
import { QuickFilterNameBody, QuickFiltersBody, type QuickFilterNameProps } from '@/components/dashboard/quick-filters';
import { FilterPickerBody, ScopeBody, ValuePaneBody } from '@/components/dashboard/scope';
import { ThresholdPaneBody } from '@/components/dashboard/threshold-pane';
import type { Words } from '@/lib/dashboard/describe';
import type { QuickFilter } from '@/lib/dashboard/queries';
import { readState, writeState, type ViewState } from '@/lib/dashboard/state';
import { Dash } from '@/testing/dash';
import { WORDS } from '@/testing/dashboard';
import { mount } from '@/testing/mount';
import { ShellKeys } from '@/testing/shell-keys';

type Scope = ComponentProps<typeof ScopeBody>;
type Pane = ComponentProps<typeof ValuePaneBody>;
type QuickLine = ComponentProps<typeof QuickFiltersBody>;

/** The props of the component a part of the scope is handed in its slot. */
type PropsOf<Slot> = Slot extends ComponentType<infer Props> ? Props : never;

/** What the scope is of. */
interface Given {
  words?: Words;
  /** A value's words; its key unless given. */
  label?: Scope['label'];
  /** What a dimension's pane lists, whichever it is. */
  values?: NonNullable<Pane['values']>['values'];
  offered?: QuickLine['offered'];
  counts?: QuickLine['counts'];
}

/** What asks a quick filter's name in a pane's foot: `made` is told of the one made, which is made at once. */
export const nameFieldOf = (made: ComponentProps<typeof QuickFilterNameBody>['onSave']) =>
  function NameField({ onSaved, ...field }: QuickFilterNameProps) {
    return (
      <QuickFilterNameBody
        {...field}
        pending={false}
        onSave={(quickFilter) => {
          made(quickFilter);
          onSaved();
        }}
      />
    );
  };

/** A threshold's pane by its parts. */
export const thresholdIn = (root: Locator) => {
  const part = (name: string) => root.getByTestId(`dashboard.threshold.${name}`);
  return {
    name: part('name'),
    rows: part('rows'),
    items: part('items'),
    rowsAlone: part('rows-alone'),
    number: part('number'),
    isNot: part('is-not'),
    apply: part('apply'),
    quickFilter: part('quick-filter'),
    back: part('back'),
  };
};

/**
 * The scope of the view `written`, which each move of its own moves on: `moves`, the states it moved
 * to, each as a state writes it; `made`, told of a quick filter made; `removed`, of one its × removes,
 * the dialog standing until its second argument is called.
 */
export async function scopeOf(written: string, { words = WORDS, label = (_, value) => value ?? 'None', values = [], offered = [], counts }: Given = {}) {
  const moves: string[] = [];
  const made = vi.fn<Parameters<typeof nameFieldOf>[0]>();
  const removed = vi.fn<(quickFilter: QuickFilter, over: () => void) => void>();
  const NameField = nameFieldOf(made);
  function ValuePane(pane: PropsOf<Scope['pane']>) {
    const [search, setSearch] = useState('');
    return <ValuePaneBody {...pane} search={search} onSearch={setSearch} values={{ values, total: values.length }} changing={false} failed={false} onTold={() => undefined} nameField={NameField} />;
  }
  const Threshold = (pane: PropsOf<Scope['threshold']>) => <ThresholdPaneBody {...pane} nameField={NameField} />;
  const Picker = (picker: PropsOf<Scope['picker']>) => <FilterPickerBody {...picker} pane={ValuePane} />;
  const Quick = (line: PropsOf<Scope['quickFilters']>) => <QuickFiltersBody {...line} offered={offered} counts={counts} changing={false} pending={false} onRemove={removed} />;
  function Held() {
    const [state, setState] = useState<ViewState>(() => readState(written));
    const onState = (next: ViewState) => {
      moves.push(writeState(next));
      setState(next);
    };
    return (
      <Dash scope={<ScopeBody state={state} label={label} words={words} onState={onState} pane={ValuePane} threshold={Threshold} picker={Picker} quickFilters={Quick} />}>
        <ShellKeys />
      </Dash>
    );
  }
  const screen = await mount(<Held />);
  const part = (name: string) => screen.getByTestId(`dashboard.${name}`);
  const chips = part('chip');
  return {
    moves,
    made,
    removed,
    /** The line of the drill path, the chips and + Filter. */
    line: screen.css('.dash-line').first(),
    chips,
    /** The chip at `index`. */
    chip: (index: number) => {
      const root = chips.nth(index);
      const of = (name: string) => root.getByTestId(`dashboard.chip.${name}`);
      return { root, sign: of('kind'), words: of('words'), not: of('not'), remove: of('remove') };
    },
    addFilter: part('add-filter'),
    /** Every dimension the picker lists, and those of its group `name`. */
    picker: part('filter.dimension'),
    dimensions: (name: string) => screen.getByRole('group', { name, exact: true }).getByTestId('dashboard.filter.dimension'),
    pane: { root: part('pane'), search: part('pane.search'), values: part('pane.value'), labels: part('pane.value.label'), isNot: part('pane.is-not'), mark: part('pane.mark'), apply: part('pane.apply'), quickFilter: part('pane.quick-filter') },
    threshold: { root: part('threshold'), ...thresholdIn(part('threshold')) },
    /** The name a pane's foot asks of the quick filter it makes. */
    name: { field: part('pane.quick-filter.name'), save: part('pane.quick-filter.save') },
    quickFilters: part('quick-filters'),
    /** The quick filter named `label`. */
    quickFilter: (label: string) => {
      const root = part('quick-filter').filter({ hasText: label });
      const of = (name: string) => root.getByTestId(`dashboard.quick-filter.${name}`);
      return { root, toggle: of('toggle'), count: of('count'), amount: of('amount'), remove: of('remove') };
    },
    /** What the × of a quick filter asks in. */
    dialog: { root: part('quick-filter.remove-dialog'), title: part('quick-filter.remove-dialog.title'), confirm: part('quick-filter.remove-dialog.confirm') },
  };
}
