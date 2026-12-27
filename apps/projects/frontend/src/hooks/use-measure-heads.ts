/**
 * The headings of a view's measures, what they read and what they do (F163.4; the mockup's
 * `heads.js`), a column's in the rows and in a table, a panel's title in a series: a press on a
 * column's heading's name sorts by it, largest first and then the other way, a series having no
 * sort; its × removes its measure, the last one having none; its menu's sign opens its panel, which
 * a change in it leaves open, since the panel is held by the measure's place and not by the
 * answer; a change in place sets the measure there. A threshold made in the panel, by Filter…, joins
 * the scope's chips, a new entry, the panel closed (F162.5).
 *
 * A heading is dragged to move its column, across the chart, or its panel, down it: a press and a
 * move of more than 4 px lift it, its name following the pointer, and a line marks where it would
 * drop, between two columns or two panels, where that moves it; a release there moves it, Esc or a
 * release on its own place leaves it, and the release's click sorts nothing. What a drag holds is the
 * page's, read on each move from the extents the presentation marks with `data-slot`, the measure's
 * place: the walk's event reading the answer again under it leaves it as it is. Its name and the line
 * are drawn by hand into the node `DragLayer` renders empty (F164.1), so that a move renders nothing;
 * the card renders as a heading lifts and as its drag ends. Where the rows keep the first measure's
 * sort by default, a move pins it to that measure, which would otherwise hand it to the new first
 * one. Each of these moves replaces the entry (F160.4), the mockup's.
 */

import { useCallback, useEffect, useLayoutEffect, useRef, useState, type ComponentType, type PointerEvent as ReactPointerEvent, type RefObject } from 'react';
import { HeadPanel, type HeadPanelProps } from '@/components/dashboard/measure-heads';
import type { Words } from '@/lib/dashboard/describe';
import { changed, measureNames, moved, removed } from '@/lib/dashboard/measures';
import { stateOf, type Answer } from '@/lib/dashboard/queries';
import { sortedBy, type Sort } from '@/lib/dashboard/sorts';
import { measureKey, readState, type Chip, type ViewState } from '@/lib/dashboard/state';
import { swallow } from '@/lib/swallow';
import { cssPx } from '@/lib/zoom';

type Measure = ViewState['measures'][number];

/** The view moved to `state`, a new entry, or the entry in place where `replace`. */
type Place = (state: ViewState, replace?: boolean) => void;

/** The pointer's travel that lifts a heading, in pixels. */
const LIFT = 4;

/** The headings of the view drawn: what they read and what they do. */
export interface Heads {
  state: ViewState;
  /** The answer drawn. */
  answer: Answer;
  /** The sort its rows are in, which a heading's name changes; none in a series, whose names sort nothing. */
  sorted: Sort | null;
  /** Each of its measures' name, and its heading's tooltip. */
  names: readonly string[];
  titles: readonly string[];
  /** The heading whose panel is open, by its measure's place. */
  open: number | null;
  /** The panel itself, which reads and writes for the measure it is on. */
  panel: ComponentType<HeadPanelProps>;
  toggle: (j: number) => void;
  close: () => void;
  /** The heading lifted and dragged, by its measure's place. */
  dragged: number | null;
  /** The node its name and the drop line are drawn into, which `DragLayer` renders empty. */
  layer: RefObject<HTMLDivElement | null>;
  sort: (j: number) => void;
  remove: (j: number) => void;
  press: (j: number, event: ReactPointerEvent<HTMLElement>) => void;
  change: (j: number, measure: Measure) => void;
  /** A threshold on a measure joins the scope, a new entry. */
  filter: (chip: Chip) => void;
}

/** The answer drawn is of the state's measures, in their order. */
const inStep = (state: ViewState, answer: Answer) => state.measures.map(measureKey).join('&') === answer.measures.map((measure) => measure.key).join('&');

/** The sort an answer is in: its rows', none for a series. */
const sortOf = (answer: Answer): Sort | null => ('sort' in answer ? answer.sort : null);

/** A measure's figure's line, or its ratio's. */
function lineOf(measure: Measure | undefined, words: Words): string | null {
  if (measure?.kind === 'simple') return words.measures?.figures?.find((figure) => figure.key === measure.figure)?.line ?? null;
  if (measure?.kind === 'ratio') return words.measures?.ratios?.find((ratio) => ratio.key === measure.key)?.line ?? null;
  return null;
}

/** A box as a drag reads it, in the window's pixels: `from` and `to` the way it goes, `low` and `high` across it. */
interface Extent {
  from: number;
  to: number;
  low: number;
  high: number;
}

/** `element`'s box for a drag down the chart, or across it. */
function extentOf(element: Element, down: boolean): Extent {
  const { left, right, top, bottom } = element.getBoundingClientRect();
  return down ? { from: top, to: bottom, low: left, high: right } : { from: left, to: right, low: top, high: bottom };
}

/** Each column's extent, or each panel's, in the measures' order: the union of its `data-slot` elements. */
function slotsOf(chart: Element, down: boolean): Extent[] {
  const by = new Map<number, Extent>();
  for (const slot of chart.querySelectorAll<HTMLElement>('[data-slot]')) {
    const box = extentOf(slot, down);
    const j = Number(slot.dataset.slot);
    const was = by.get(j) ?? box;
    by.set(j, { from: Math.min(was.from, box.from), to: Math.max(was.to, box.to), low: Math.min(was.low, box.low), high: Math.max(was.high, box.high) });
  }
  return [...by.keys()].sort((a, b) => a - b).map((j) => by.get(j)!);
}

/** What a drag reads of the hook and sets on it. */
interface DragHook {
  /** The view as last drawn, which a release moves. */
  latest: RefObject<{ state: ViewState | null; answer: Answer | undefined; place: Place }>;
  layer: RefObject<HTMLDivElement | null>;
  /** The drag's end, which the view's leaving calls. */
  ending: RefObject<(() => void) | null>;
  setOpen: (open: number | null) => void;
  setDragged: (dragged: number | null) => void;
}

/**
 * A heading's drag, from its press: lifted by the pointer's travel, its name following the pointer
 * and the line marking its drop; a release moves its column or its panel, and Esc puts it back.
 */
class HeadDrag {
  private readonly j: number;
  private readonly head: HTMLElement;
  private readonly chart: Element;
  /** The headings stand under each other, a series' panels', and it is dragged down the chart; else across it. */
  private readonly down: boolean;
  private readonly start: { x: number; y: number };
  private readonly grip: DOMRect;
  // The heading's name following the pointer, and the line marking the drop while there is one.
  private readonly ghost: HTMLDivElement;
  private readonly mark: HTMLDivElement;
  private readonly hook: DragHook;
  private lifted = false;
  private off = false;
  private at: number | null = null;
  // The listeners, each the same function from the press to the end.
  private readonly onMove = (moving: PointerEvent) => this.move(moving);
  private readonly onUp = () => this.up();
  private readonly onEnd = () => this.end();
  private readonly onKey = (key: KeyboardEvent) => this.escape(key);

  constructor(j: number, event: ReactPointerEvent<HTMLElement>, name: string, hook: DragHook) {
    this.j = j;
    this.head = event.currentTarget;
    this.chart = this.head.closest('.dash-chart')!;
    this.down = this.head.closest('.dash-phead') !== null;
    this.start = { x: event.clientX, y: event.clientY };
    this.grip = this.head.getBoundingClientRect();
    this.ghost = document.createElement('div');
    this.ghost.className = 'dash-dragghost';
    this.ghost.dataset.testid = 'dashboard.drag-ghost';
    this.ghost.textContent = name;
    this.mark = document.createElement('div');
    this.mark.className = this.down ? 'dash-dropmark down' : 'dash-dropmark';
    this.mark.dataset.testid = 'dashboard.drop-mark';
    this.hook = hook;
  }

  /** Follows the pointer and the keys until the drag ends. */
  follow(): void {
    window.addEventListener('pointermove', this.onMove);
    window.addEventListener('pointerup', this.onUp);
    window.addEventListener('pointercancel', this.onEnd);
    window.addEventListener('keydown', this.onKey, true);
    this.hook.ending.current = this.onEnd;
  }

  private lower(): void {
    this.ghost.remove();
    this.mark.remove();
    this.hook.setDragged(null);
  }

  private move(moving: PointerEvent): void {
    if (this.off) return;
    const slots = slotsOf(this.chart, this.down);
    if (!this.lifted) {
      if ((Math.abs(moving.clientX - this.start.x) < LIFT && Math.abs(moving.clientY - this.start.y) < LIFT) || slots.length < 2) return;
      this.lifted = true;
      this.hook.setOpen(null);
      this.hook.setDragged(this.j);
      this.hook.layer.current!.append(this.ghost);
      if (this.head.contains(document.activeElement)) (document.activeElement as HTMLElement).blur();
    }
    // The pointer and the boxes are the window's pixels; the ghost and the line stand in the page's.
    this.ghost.style.left = `${cssPx(moving.clientX - (this.start.x - this.grip.left))}px`;
    this.ghost.style.top = `${cssPx(moving.clientY - (this.start.y - this.grip.top))}px`;
    // The drop's place: the number of columns, or panels, whose middle the pointer is past.
    const pointer = this.down ? moving.clientY : moving.clientX;
    const k = slots.filter((slot) => (slot.from + slot.to) / 2 < pointer).length;
    this.at = k === this.j || k === this.j + 1 ? null : k;
    const line = this.at === null ? null : this.lineAt(this.at, slots);
    if (line === null) {
      this.mark.remove();
      return;
    }
    const [along, across, length] = this.down ? (['top', 'left', 'width'] as const) : (['left', 'top', 'height'] as const);
    this.mark.style[along] = `${line.at}px`;
    this.mark.style[across] = `${line.low}px`;
    this.mark.style[length] = `${line.length}px`;
    if (!this.mark.isConnected) this.ghost.after(this.mark);
  }

  /** The line of a drop at the place `at`, in the page's pixels: along the drag, and from where across it and how long, inside what the main area shows; none where the drop is out of its sight. */
  private lineAt(at: number, slots: readonly Extent[]): { at: number; low: number; length: number } | null {
    const last = slots[slots.length - 1];
    const gap = (slots[1].from - slots[0].to) / 2;
    const edges = [slots[0].from - gap, ...slots.slice(1).map((slot, index) => (slots[index].to + slot.from) / 2), last.to + gap];
    const main = extentOf(this.head.closest('.dash-main')!, this.down);
    const bounds = extentOf(this.head.closest('.dash-tablewrap') ?? this.chart, this.down);
    const edge = edges[at];
    if (edge < Math.max(main.from, bounds.from) || edge > Math.min(main.to, bounds.to)) return null;
    const low = Math.max(Math.min(...slots.map((slot) => slot.low)), main.low, bounds.low);
    // Across the chart the line runs down to its foot; down it, as wide as the panels.
    const high = Math.min(this.down ? Math.max(...slots.map((slot) => slot.high)) : bounds.high, main.high);
    return { at: cssPx(edge) - 1, low: cssPx(low), length: cssPx(Math.max(0, high - low)) };
  }

  private end(): void {
    window.removeEventListener('pointermove', this.onMove);
    window.removeEventListener('pointerup', this.onUp);
    window.removeEventListener('pointercancel', this.onEnd);
    window.removeEventListener('keydown', this.onKey, true);
    this.hook.ending.current = null;
    if (this.lifted && !this.off) this.lower();
  }

  private up(): void {
    this.end();
    if (!this.lifted) return;
    // The release's click is the drag's, not the heading's sort.
    swallow('click');
    const { state: was, answer: drawn, place: to } = this.hook.latest.current;
    if (this.off || this.at === null || was === null || drawn === undefined || !inStep(was, drawn)) return;
    const next = moved(was, this.j, this.at);
    const sort = sortOf(drawn);
    to(was.sort === null && sort !== null && drawn.measures.some((measure) => measure.key === sort.column) ? { ...next, sort } : next, true);
  }

  // Esc puts the heading back; the release that follows is still the drag's, and moves nothing.
  private escape(key: KeyboardEvent): void {
    if (key.key !== 'Escape' || !this.lifted || this.off) return;
    key.stopPropagation();
    key.preventDefault();
    this.off = true;
    this.at = null;
    this.lower();
  }
}

/** The headings of `answer`, the view's drawn for `state`, named by the catalogue's `words`; none before both stand. */
export function useMeasureHeads(state: ViewState | null, answer: Answer | undefined, place: Place, words: Words): Heads | null {
  const [open, setOpen] = useState<number | null>(null);
  const [dragged, setDragged] = useState<number | null>(null);
  const layer = useRef<HTMLDivElement>(null);
  const names = answer === undefined ? [] : measureNames(answer, words);
  const latest = useRef({ state, answer, place, names });
  useLayoutEffect(() => {
    latest.current = { state, answer, place, names };
  });
  // A drag's listeners, taken off as it ends or as the view leaves.
  const ending = useRef<(() => void) | null>(null);
  useEffect(() => () => ending.current?.(), []);
  const close = useCallback(() => setOpen(null), []);

  const press = useCallback((j: number, event: ReactPointerEvent<HTMLElement>) => {
    const now = latest.current;
    if (event.button !== 0 || (event.target as Element).closest('.ctl, .dash-headpane') !== null) return;
    if (now.state === null || now.answer === undefined || now.state.measures.length < 2 || !inStep(now.state, now.answer)) return;
    new HeadDrag(j, event, now.names[j], { latest, layer, ending, setOpen, setDragged }).follow();
  }, []);

  if (state === null || answer === undefined) return null;
  const shown = readState(stateOf(answer.address)).measures;
  const sorted = sortOf(answer);
  const drag = answer.measures.length < 2 ? null : `Drag to move the ${sorted === null ? 'panel' : 'column'}`;
  const titles = answer.measures.map((answered, j) =>
    [names[j], lineOf(shown[j], words), answered.refused === null ? null : `Refused by ${answer.by.label}: ${answered.refused}`, drag].filter(Boolean).join('\n'),
  );
  return {
    state,
    answer,
    sorted,
    names,
    titles,
    open,
    panel: HeadPanel,
    toggle: (j) => setOpen((was) => (was === j ? null : j)),
    close,
    dragged,
    layer,
    sort: (j) => {
      const column = answer.measures[j].key;
      if (sorted !== null && state.measures.some((measure) => measureKey(measure) === column)) place({ ...state, sort: sortedBy(sorted, column) }, true);
    },
    remove: (j) => {
      const next = removed(state, answer.measures[j].key);
      if (next === state) return;
      setOpen(null);
      place(next, true);
    },
    press,
    change: (j, measure) => place(changed(state, j, measure), true),
    filter: (chip) => {
      setOpen(null);
      place({ ...state, chips: [...state.chips, chip], selected: null });
    },
  };
}
