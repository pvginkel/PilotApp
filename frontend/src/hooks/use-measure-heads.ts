/**
 * The headings of a view's measures, what they read and what they do (F163.4; the mockup's
 * `heads.js`): a press on a heading's name sorts by its column, largest first and then the other
 * way; its × removes its measure, the last one having none; its menu's sign opens its panel, which
 * a change in it leaves open, since the panel is held by the measure's place and not by the
 * answer; a change in place sets the measure there. A threshold made in the panel, by Filter…, joins
 * the scope's chips, a new entry, the panel closed (F162.5).
 *
 * A heading is dragged to move its column: a press and a move of more than 4 px lift it, its name
 * following the pointer, and a line marks where it would drop, between two columns, where that
 * moves it; a release there moves it, Esc or a release on its own place leaves it, and the
 * release's click sorts nothing. What a drag holds is the page's, read on each move from the
 * columns' extents the presentation marks with `data-slot`, the measure's place: the walk's event
 * reading the rows again under it leaves it as it is. Its name and the line are drawn by hand into
 * the node `DragLayer` renders empty (F164.1), so that a move renders nothing; the card renders as
 * a heading lifts and as its drag ends. Where the rows keep the first measure's sort by default, a
 * move pins it to that measure, which would otherwise hand it to the new first one. Each of these
 * moves replaces the entry (F160.4), the mockup's.
 */

import { useCallback, useEffect, useLayoutEffect, useRef, useState, type PointerEvent as ReactPointerEvent, type RefObject } from 'react';
import { useViewWords } from '@/hooks/use-view-words';
import type { Words } from '@/lib/dashboard/describe';
import { changed, measureNames, moved, removed } from '@/lib/dashboard/measures';
import { stateOf } from '@/lib/dashboard/queries';
import type { Rows } from '@/lib/dashboard/rows-layout';
import { sortedBy } from '@/lib/dashboard/sorts';
import { measureKey, readState, type Chip, type ViewState } from '@/lib/dashboard/state';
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
  rows: Rows;
  /** Each of its measures' name, and its heading's tooltip. */
  names: readonly string[];
  titles: readonly string[];
  /** The heading whose panel is open, by its measure's place. */
  open: number | null;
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
const inStep = (state: ViewState, rows: Rows) => state.measures.map(measureKey).join('&') === rows.measures.map((measure) => measure.key).join('&');

/** A measure's figure's line, or its ratio's. */
function lineOf(measure: Measure | undefined, words: Words): string | null {
  if (measure?.kind === 'simple') return words.measures?.figures?.find((figure) => figure.key === measure.figure)?.line ?? null;
  if (measure?.kind === 'ratio') return words.measures?.ratios?.find((ratio) => ratio.key === measure.key)?.line ?? null;
  return null;
}

/** Each column's extent sideways, in the measures' order: the union of its `data-slot` elements. */
function slotsOf(chart: Element): { left: number; right: number; top: number }[] {
  const by = new Map<number, { left: number; right: number; top: number }>();
  for (const slot of chart.querySelectorAll<HTMLElement>('[data-slot]')) {
    const box = slot.getBoundingClientRect();
    const j = Number(slot.dataset.slot);
    const was = by.get(j);
    by.set(j, was === undefined ? { left: box.left, right: box.right, top: box.top } : { left: Math.min(was.left, box.left), right: Math.max(was.right, box.right), top: Math.min(was.top, box.top) });
  }
  return [...by.keys()].sort((a, b) => a - b).map((j) => by.get(j)!);
}

/** What a drag reads of the hook and sets on it. */
interface DragHook {
  /** The view as last drawn, which a release moves. */
  latest: RefObject<{ state: ViewState | null; rows: Rows | undefined; place: Place }>;
  layer: RefObject<HTMLDivElement | null>;
  /** The drag's end, which the view's leaving calls. */
  ending: RefObject<(() => void) | null>;
  setOpen: (open: number | null) => void;
  setDragged: (dragged: number | null) => void;
}

/**
 * A heading's drag, from its press: lifted by the pointer's travel, its name following the pointer
 * and the line marking its drop; a release moves its column, and Esc puts it back.
 */
class HeadDrag {
  private readonly j: number;
  private readonly head: HTMLElement;
  private readonly chart: Element;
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
    this.start = { x: event.clientX, y: event.clientY };
    this.grip = this.head.getBoundingClientRect();
    this.ghost = document.createElement('div');
    this.ghost.className = 'dash-dragghost';
    this.ghost.dataset.testid = 'dashboard.drag-ghost';
    this.ghost.textContent = name;
    this.mark = document.createElement('div');
    this.mark.className = 'dash-dropmark';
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
    const slots = slotsOf(this.chart);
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
    // The drop's place: the number of columns whose middle the pointer is past.
    const k = slots.filter((slot) => (slot.left + slot.right) / 2 < moving.clientX).length;
    this.at = k === this.j || k === this.j + 1 ? null : k;
    let line: { left: number; top: number; height: number } | null = null;
    if (this.at !== null) {
      const gap = (slots[1].left - slots[0].right) / 2;
      const edges = [slots[0].left - gap, ...slots.slice(1).map((slot, index) => (slots[index].right + slot.left) / 2), slots[slots.length - 1].right + gap];
      const main = this.head.closest('.dash-main')!.getBoundingClientRect();
      const bounds = (this.head.closest('.dash-tablewrap') ?? this.chart).getBoundingClientRect();
      const top = Math.max(Math.min(...slots.map((slot) => slot.top)), main.top, bounds.top);
      const bottom = Math.min(bounds.bottom, main.bottom);
      const x = edges[this.at];
      if (x >= Math.max(main.left, bounds.left) && x <= Math.min(main.right, bounds.right)) line = { left: cssPx(x) - 1, top: cssPx(top), height: cssPx(Math.max(0, bottom - top)) };
    }
    if (line === null) {
      this.mark.remove();
      return;
    }
    this.mark.style.left = `${line.left}px`;
    this.mark.style.top = `${line.top}px`;
    this.mark.style.height = `${line.height}px`;
    if (!this.mark.isConnected) this.ghost.after(this.mark);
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
    const eat = (click: MouseEvent) => {
      click.stopPropagation();
      click.preventDefault();
    };
    window.addEventListener('click', eat, true);
    setTimeout(() => window.removeEventListener('click', eat, true), 0);
    const { state: was, rows: drawn, place: to } = this.hook.latest.current;
    if (this.off || this.at === null || was === null || drawn === undefined || !inStep(was, drawn)) return;
    const next = moved(was, this.j, this.at);
    to(was.sort === null && drawn.measures.some((measure) => measure.key === drawn.sort.column) ? { ...next, sort: drawn.sort } : next, true);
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

/** The headings of `rows`, the view's answer drawn for `state`; none before both stand. */
export function useMeasureHeads(state: ViewState | null, rows: Rows | undefined, place: Place): Heads | null {
  const words = useViewWords();
  const [open, setOpen] = useState<number | null>(null);
  const [dragged, setDragged] = useState<number | null>(null);
  const layer = useRef<HTMLDivElement>(null);
  const names = rows === undefined ? [] : measureNames(rows, words);
  const latest = useRef({ state, rows, place, names });
  useLayoutEffect(() => {
    latest.current = { state, rows, place, names };
  });
  // A drag's listeners, taken off as it ends or as the view leaves.
  const ending = useRef<(() => void) | null>(null);
  useEffect(() => () => ending.current?.(), []);
  const close = useCallback(() => setOpen(null), []);

  const press = useCallback((j: number, event: ReactPointerEvent<HTMLElement>) => {
    const now = latest.current;
    if (event.button !== 0 || (event.target as Element).closest('.ctl, .dash-headpane') !== null) return;
    if (now.state === null || now.rows === undefined || now.state.measures.length < 2 || !inStep(now.state, now.rows)) return;
    new HeadDrag(j, event, now.names[j], { latest, layer, ending, setOpen, setDragged }).follow();
  }, []);

  if (state === null || rows === undefined) return null;
  const shown = readState(stateOf(rows.address)).measures;
  const many = rows.measures.length > 1;
  const titles = rows.measures.map((answered, j) =>
    [names[j], lineOf(shown[j], words), answered.refused === null ? null : `Refused by ${rows.by.label}: ${answered.refused}`, many ? 'Drag to move the column' : null].filter(Boolean).join('\n'),
  );
  return {
    state,
    rows,
    names,
    titles,
    open,
    toggle: (j) => setOpen((was) => (was === j ? null : j)),
    close,
    dragged,
    layer,
    sort: (j) => {
      const column = rows.measures[j].key;
      if (state.measures.some((measure) => measureKey(measure) === column)) place({ ...state, sort: sortedBy(rows.sort, column) }, true);
    },
    remove: (j) => {
      const next = removed(state, rows.measures[j].key);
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
