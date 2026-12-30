/**
 * The measures are the view's columns, with no chip (F163.4, F163.5; the mockup's `heads.js` and
 * `view.js`): each shown and changed in its heading, a column's in the rows and in a table and a
 * panel's title in a series, through what `use-measure-heads.ts` gives.
 *
 * A heading is the measure's name (`measures.ts`), which sorts by its column, with the arrow of the
 * sort the rows are drawn in, and in a series sorts nothing; at its right the menu's sign and a ×, the last measure having none:
 * both show under the pointer and while the keyboard's focus is inside the heading, a name cut to
 * its column then cut short of them. The menu's sign opens the heading's panel under it, held in
 * the window so that a table's scroll does not cut it: the aggregate and the grain of a figure's
 * measure, a ratio's two sides; Filter…, which opens the threshold's pane on the measure in the
 * panel's place (`threshold-pane.tsx`, F162.5), its head's arrow the way back; and a person's ratio's
 * Edit…, its form in the panel's place (`ratio-form.tsx`). It closes by its ×, by Esc and by a press
 * outside it. A heading lifted fades in place, its name following the pointer and a line marking
 * its drop.
 *
 * + Measure lists the catalogue's measures in their groups and adds one as the last column, the
 * entry in place (F160.4); its ratios, the built-in ones, then the stored ones, a person's with a
 * pencil and a × on hover, and New ratio… (F163.6). A ratio loaded from the workflow's file stands
 * there as a built-in one does, with neither: no one changes or removes it. The pencil and New
 * ratio… open the ratio's form in the list's place, a new one joining the view's columns as it is
 * saved; the × asks in a dialog, and the ratio removed leaves every open tab. Where the By refuses a
 * measure, the card says which, and the one that stands in for it where one does (F163.5). `AddMeasure`,
 * `MeasureMenu` and `HeadPanel` read and write; what stands is `AddMeasureBody`'s, `MeasureMenuBody`'s
 * and `HeadPanelBody`'s.
 */

import { useLayoutEffect, useRef, useState, type ComponentType, type RefObject } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Ellipsis, Filter, Pencil, Plus, Trash2, X } from 'lucide-react';
import { ConfirmDialog, cssPx, LAYERS, onceSized, Popover, useDismiss } from 'pilot-ui';
import type { Heads } from '@/hooks/use-measure-heads';
import { useWordsAgain } from '@/hooks/use-view-words';
import { useRatioWrites } from '@/hooks/use-view-writes';
import { measureWords, type Words } from '@/lib/dashboard/describe';
import { added, aggregatesOf, grainOf, grainsOf, measureMenu, overGrain, RATIOS } from '@/lib/dashboard/measures';
import { catalogueQuery, type CustomRatio } from '@/lib/dashboard/queries';
import { measureKey, readState, scopeKey, type ViewState } from '@/lib/dashboard/state';
import { cn } from '@/lib/utils';
import { RatioForm, type RatioFormProps } from './ratio-form';
import { Segmented } from './segmented';
import { ThresholdPane, type ThresholdPaneProps } from './threshold-pane';

/** The view moved to `state`, a new entry, or the entry in place where `replace`. */
type Place = (state: ViewState, replace?: boolean) => void;

interface MeasureHeadProps {
  heads: Heads;
  words: Words;
  /** The measure's place among the answer's. */
  j: number;
  /** Its name cut to its column at rest, and short of its controls under the pointer; none where its column grows to the name whole. */
  cut?: { rest: string; hover: string };
}

/** A measure's heading: its name, which sorts, the arrow of the sort, the menu's sign and its ×; its panel under it while open. */
export function MeasureHead({ heads, words, j, cut }: MeasureHeadProps) {
  const answered = heads.answer.measures[j];
  const name = heads.names[j];
  const open = heads.open === j;
  const anchor = useDismiss(LAYERS.popover, open, heads.close);
  const [pointed, setPointed] = useState(false);
  const [focused, setFocused] = useState(false);
  const sorted = heads.sorted?.column === answered.key ? heads.sorted.direction : null;
  const shown = cut === undefined ? name : pointed || focused || open ? cut.hover : cut.rest;
  const press = sorted === 'desc' ? 'A press sorts the smallest first' : 'A press sorts by it, the largest first';
  const text = (
    <span className="t" data-testid="dashboard.heads.measure">
      {shown}
    </span>
  );
  return (
    <div
      ref={anchor}
      className={cn('dash-mhead', sorted !== null && 'on', open && 'open', answered.refused !== null && 'refused', heads.dragged === j && 'dragging')}
      onPointerDown={(event) => heads.press(j, event)}
      onPointerEnter={() => setPointed(true)}
      onPointerLeave={() => setPointed(false)}
      onFocus={() => setFocused(true)}
      onBlur={(event) => setFocused(event.currentTarget.contains(event.relatedTarget as Node | null))}
      data-testid="dashboard.measure"
    >
      {heads.sorted === null ? (
        <span className="name" title={heads.titles[j]}>
          {text}
        </span>
      ) : (
        <button type="button" className="name" title={`${heads.titles[j]}\n${press}`} onClick={() => heads.sort(j)} data-testid="dashboard.measure.sort">
          {text}
          {sorted !== null && (
            <span className="arr" aria-hidden="true" data-testid="dashboard.measure.arrow">
              {sorted === 'asc' ? '▲' : '▼'}
            </span>
          )}
        </button>
      )}
      <button
        type="button"
        className="ctl menu"
        title="Change this measure"
        aria-label={`Change the measure ${name}`}
        aria-haspopup="dialog"
        aria-expanded={open}
        onClick={() => heads.toggle(j)}
        data-testid="dashboard.measure.menu"
      >
        <Ellipsis className="icon" aria-hidden="true" />
      </button>
      {heads.answer.measures.length > 1 && (
        <button type="button" className="ctl x" title="Remove this measure" aria-label={`Remove the measure ${name}`} onClick={() => heads.remove(j)} data-testid="dashboard.measure.remove">
          <X className="icon" aria-hidden="true" />
        </button>
      )}
      {open && heads.state.measures[j] !== undefined && <heads.panel heads={heads} words={words} j={j} anchor={anchor} />}
    </div>
  );
}

const capital = (text: string) => `${text.charAt(0).toUpperCase()}${text.slice(1)}`;

/** A measure as a state writes it, in its words. */
const writtenWords = (written: string, words: Words) => measureWords(readState(`m=${written}`).measures[0], words);

/** The custom ratios stored, a person's and those of the workflow's file; none until read. */
const useStoredRatios = (): readonly CustomRatio[] => useQuery(catalogueQuery('stored')).data?.custom_ratios ?? [];

/** The person's ratio among `stored` under `key`, which its form changes; none for another ratio. */
const personsRatio = (stored: readonly CustomRatio[], key: string) => stored.find((ratio) => ratio.key === key && ratio.origin === 'person');

/** A box placed under its heading, `anchor`, at each draw, the heading moving with the answer, and as anything scrolls; in a page that is hidden it stands as it was, and is placed as the page is shown. */
function usePlacedUnder(anchor: RefObject<HTMLDivElement | null>): RefObject<HTMLDivElement | null> {
  const box = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    let letGo = () => {};
    const place = () => {
      letGo();
      const [heading, own] = [anchor.current, box.current];
      if (heading === null || own === null) return;
      letGo = onceSized(heading, () => {
        const at = heading.getBoundingClientRect();
        own.style.top = `${cssPx(at.bottom) + 6}px`;
        own.style.left = `${Math.max(12, Math.min(cssPx(at.left), cssPx(window.innerWidth) - own.offsetWidth - 12))}px`;
      });
    };
    place();
    window.addEventListener('scroll', place, true);
    window.addEventListener('resize', place);
    return () => {
      letGo();
      window.removeEventListener('scroll', place, true);
      window.removeEventListener('resize', place);
    };
  });
  return box;
}

export interface HeadPanelProps {
  heads: Heads;
  words: Words;
  /** The measure's place among the state's. */
  j: number;
  /** The heading it stands under. */
  anchor: RefObject<HTMLDivElement | null>;
}

/** A heading's panel on the ratios stored, the panes in it ones that read and write. */
export function HeadPanel(props: HeadPanelProps) {
  useWordsAgain();
  return <HeadPanelBody {...props} stored={useStoredRatios()} threshold={ThresholdPane} form={RatioForm} />;
}

interface HeadPanelBodyProps extends HeadPanelProps {
  /** The custom ratios stored, a person's of which has Edit…. */
  stored: readonly CustomRatio[];
  /** What Filter… opens. */
  threshold: ComponentType<ThresholdPaneProps>;
  /** What Edit… opens. */
  form: ComponentType<RatioFormProps>;
}

/**
 * A heading's panel, under it, held in the window so that a table's scroll does not cut it: the
 * measure's aggregate and grain, or a ratio's sides; Filter…, and a person's ratio's Edit…, each
 * opening in the panel's place.
 */
export function HeadPanelBody({ heads, words, j, anchor, stored, threshold: Threshold, form: Form }: HeadPanelBodyProps) {
  const measure = heads.state.measures[j];
  const [shows, setShows] = useState<'measure' | 'filter' | 'ratio'>('measure');
  const box = usePlacedUnder(anchor);
  const name = measureWords(measure, words);
  const figure = measure.kind === 'simple' ? words.measures?.figures?.find((each) => each.key === measure.figure) : undefined;
  const ratio = measure.kind === 'ratio' ? words.measures?.ratios?.find((each) => each.key === measure.key) : undefined;
  const persons = measure.kind === 'ratio' ? personsRatio(stored, measure.key) : undefined;
  const back = () => setShows('measure');
  return (
    <div ref={box} className="popover dash-headpane" role="dialog" aria-label={`The measure ${name}`} data-testid="dashboard.measure-pane">
      {shows === 'filter' ? (
        <Threshold measure={measure} chip={null} words={words} onDone={heads.filter} onClose={heads.close} onBack={back} />
      ) : shows === 'ratio' && persons !== undefined ? (
        <Form ratio={persons} scope={scopeKey(heads.state)} words={words} onSaved={back} onBack={back} />
      ) : (
        <div className="dash-valuepane">
          <div className="panehead">
            <span className="t" title={name} data-testid="dashboard.measure-pane.name">
              {name}
            </span>
            <button type="button" className="btn btn-ghost btn-sm btn-icon" title="Close" aria-label="Close" onClick={heads.close} data-testid="dashboard.measure-pane.close">
              <X className="icon" aria-hidden="true" />
            </button>
          </div>
          {measure.kind === 'simple' ? (
            <>
              <div className="menu-head">Aggregate</div>
              <Segmented
                label="Aggregate"
                value={measure.aggregate}
                onChange={(aggregate) => {
                  if (aggregate !== measure.aggregate) heads.change(j, { ...measure, aggregate });
                }}
                options={aggregatesOf(words.measures, measure.figure).map((aggregate) => ({
                  value: aggregate.key,
                  label: aggregate.label,
                  title: aggregate.line,
                  testId: `dashboard.measure-pane.aggregate.${aggregate.key}`,
                }))}
              />
              <div className="menu-head" title="The aggregate takes the figure of each item: a part's items each sum their fact's rows first">
                Over items at the grain of
              </div>
              <Segmented
                label="Grain"
                value={grainOf(words.measures, measure)}
                onChange={(grain) => {
                  if (grain !== null && grain !== grainOf(words.measures, measure)) heads.change(j, overGrain(words.measures, measure, grain));
                }}
                options={grainsOf(words.measures, words.dimensions, measure.figure).map((grain) => ({
                  value: grain.key,
                  label: capital(grain.one),
                  testId: `dashboard.measure-pane.grain.${grain.key}`,
                }))}
              />
              {figure !== undefined && <p className="note">{figure.line}</p>}
            </>
          ) : (
            <p className="note" data-testid="dashboard.measure-pane.ratio">
              {measure.kind === 'ratio'
                ? (ratio?.line ?? (ratio === undefined ? measure.key : `${writtenWords(ratio.numerator, words)} ÷ ${writtenWords(ratio.denominator, words)}`))
                : `${measureWords(measure.numerator, words)} ÷ ${measureWords(measure.denominator, words)}`}
            </p>
          )}
          <div className="row">
            <span className="grow" />
            <button
              type="button"
              className="btn btn-sm"
              title={measure.kind === 'simple' ? 'Filter or mark by this measure: the By’s rows, or each item' : 'Filter or mark the By’s rows by this ratio'}
              onClick={() => setShows('filter')}
              data-testid="dashboard.measure-pane.filter"
            >
              <Filter className="icon" aria-hidden="true" />
              Filter…
            </button>
            {persons !== undefined && (
              <button type="button" className="btn btn-sm" title="Change this ratio, for everyone" onClick={() => setShows('ratio')} data-testid="dashboard.measure-pane.edit">
                <Pencil className="icon" aria-hidden="true" />
                Edit…
              </button>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

/**
 * The node a heading's drag draws into by hand, its name following the pointer and the line marking
 * where it would drop: rendered empty, with no children for React to reconcile (F164.1).
 */
export function DragLayer({ layer }: { layer: Heads['layer'] }) {
  return <div ref={layer} className="dash-draglayer" />;
}

interface AddMeasureProps {
  state: ViewState;
  words: Words;
  onState: Place;
}

/** + Measure, which leads the card head's right group, and the write that removes a ratio. */
export function AddMeasure(props: AddMeasureProps) {
  const { remove } = useRatioWrites();
  return <AddMeasureBody {...props} pending={remove.isPending} onRemove={(ratio, over) => remove.mutate(ratio, { onSettled: over })} menu={MeasureMenu} />;
}

interface AddMeasureBodyProps extends AddMeasureProps {
  /** A remove is under way. */
  pending: boolean;
  /** Removes a person's ratio for everyone, `over` called once the write has ended, well or not. */
  onRemove: (ratio: CustomRatio, over: () => void) => void;
  /** The list the button opens. */
  menu: ComponentType<MeasureMenuProps>;
}

/** The button and the list it opens, the catalogue's measures in their groups, one picked joining the columns at their end; and the dialog a ratio's × asks in. */
export function AddMeasureBody({ state, words, onState, pending, onRemove, menu: Menu }: AddMeasureBodyProps) {
  const [removing, setRemoving] = useState<CustomRatio | null>(null);
  return (
    <>
      <Popover
        label="Add a measure"
        className="dash-list-pop end"
        testId="dashboard.add-measure.pop"
        trigger={({ open, toggle }) => (
          <button type="button" className="btn btn-sm" aria-haspopup="dialog" aria-expanded={open} title="Add a measure: a column" onClick={toggle} data-testid="dashboard.add-measure">
            <Plus className="icon" aria-hidden="true" />
            Measure
          </button>
        )}
      >
        {(close) => (
          <Menu
            state={state}
            words={words}
            onPick={(measure) => {
              close();
              onState(added(state, measure), true);
            }}
            onRemove={(ratio) => {
              close();
              setRemoving(ratio);
            }}
          />
        )}
      </Popover>
      {removing !== null && (
        <ConfirmDialog
          title={`Remove the ratio "${removing.name}"?`}
          lines={['It is removed for everyone.']}
          note="A view that shows it, here or saved, shows without it."
          act={{ label: 'Remove ratio', icon: Trash2 }}
          pending={pending}
          onConfirm={() => onRemove(removing, () => setRemoving(null))}
          onCancel={() => setRemoving(null)}
          testId="dashboard.ratio.remove-dialog"
        />
      )}
    </>
  );
}

interface MeasureMenuProps {
  state: ViewState;
  words: Words;
  onPick: (measure: ViewState['measures'][number]) => void;
  onRemove: (ratio: CustomRatio) => void;
}

/** + Measure's list on the ratios stored, their form one that writes. */
function MeasureMenu(props: MeasureMenuProps) {
  useWordsAgain();
  return <MeasureMenuBody {...props} stored={useStoredRatios()} form={RatioForm} />;
}

/** + Measure's list, or a ratio's form in its place: a new ratio's, or a person's ratio's to change. */
export function MeasureMenuBody({ state, words, onPick, onRemove, stored, form: Form }: MeasureMenuProps & Pick<HeadPanelBodyProps, 'stored' | 'form'>) {
  const [form, setForm] = useState<{ ratio: CustomRatio | null } | null>(null);
  if (words.measures === undefined) return <p className="empty dash-pane-wait">Loading the measures…</p>;
  if (form !== null) {
    return (
      <Form
        ratio={form.ratio}
        scope={scopeKey(state)}
        words={words}
        onSaved={(key) => (form.ratio === null ? onPick({ kind: 'ratio', key }) : setForm(null))}
        onBack={() => setForm(null)}
      />
    );
  }
  const shown = new Set(state.measures.map(measureKey));
  return (
    <div className="dash-dimlist" data-testid="dashboard.add-measure.list">
      {measureMenu(words.measures).map((group) => (
        <div key={group.heading} role="group" aria-label={group.heading} className="dash-dimgroup" data-testid="dashboard.add-measure.group">
          <div className="menu-head">{group.heading}</div>
          {group.entries.map((entry) => {
            const key = measureKey(entry.measure);
            const on = shown.has(key);
            const ratio = entry.measure.kind === 'ratio' ? personsRatio(stored, entry.measure.key) : undefined;
            return (
              <div key={key} className={cn('dash-dimrow', on && 'on')} data-key={key} data-testid="dashboard.add-measure.entry">
                <button type="button" className="menu-item" title={entry.line ?? undefined} aria-current={on || undefined} onClick={() => onPick(entry.measure)} data-testid="dashboard.add-measure.entry.pick">
                  <span className="t">{entry.label}</span>
                </button>
                {ratio !== undefined && (
                  <>
                    <button
                      type="button"
                      className="act"
                      title="Change this ratio, for everyone"
                      aria-label={`Change the ratio ${ratio.name}`}
                      onClick={() => setForm({ ratio })}
                      data-testid="dashboard.add-measure.entry.edit"
                    >
                      <Pencil className="icon" aria-hidden="true" />
                    </button>
                    <button
                      type="button"
                      className="act"
                      title="Remove this ratio, for everyone"
                      aria-label={`Remove the ratio ${ratio.name}`}
                      onClick={() => onRemove(ratio)}
                      data-testid="dashboard.add-measure.entry.remove"
                    >
                      <X className="icon" aria-hidden="true" />
                    </button>
                  </>
                )}
              </div>
            );
          })}
          {group.heading === RATIOS && (
            <div className="dash-dimrow">
              <button type="button" className="menu-item" title="A numerator over a denominator, for everyone" onClick={() => setForm({ ratio: null })} data-testid="dashboard.add-measure.new-ratio">
                <span className="t">New ratio…</span>
              </button>
            </div>
          )}
        </div>
      ))}
    </div>
  );
}

/** What the By refuses of the measures drawn, each with the one that stands in for it where one does. */
export function Refused({ heads, words }: { heads: Heads; words: Words }) {
  const { answer, names } = heads;
  const refused = answer.measures.flatMap((measure, j) => (measure.refused === null ? [] : [{ measure, name: names[j] }]));
  if (refused.length === 0) return null;
  return (
    <div className="dash-refused" data-testid="dashboard.refused">
      {refused.map(({ measure, name }) => (
        <p key={measure.key} data-testid="dashboard.refused.measure">
          {`${answer.by.label} refuses ${name}: ${measure.refused}`}
          {measure.stand_in !== null && `; ${words.measures === undefined ? measure.stand_in.label : writtenWords(measure.stand_in.key, words)} stands in for it`}.
        </p>
      ))}
    </div>
  );
}
