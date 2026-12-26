/**
 * The geometry of a view in order or over time (F163.3, F164.1), the mockup's `series.js` carried
 * over with no DOM in it: from an answer and a width to the marks of its plot, which
 * `series-paint.ts` puts on the page by hand.
 *
 * A panel per measure, under each other over one axis of the answer's points, the earliest first,
 * each on its own scale: a sum or a count a column a point, stacked by the color; a measure over the
 * items of a part a dot an item, side by side within its point; any other measure, and a sum with
 * the columns off, a dot a point in its largest color value's hue, joined by a line over time. Of the
 * dots, and of the rest of what a panel draws, `series-draws.ts` says which (F164.2): a ring round
 * each outlier, the peers' median dashed, and the band, the rolling quartiles as an area with the
 * rolling median through it, an items' panel's broken between two points, where no item stands.
 * Under Relative a panel with a median reads in multiples of it, its scale's words and the median's,
 * "1×"; no mark moves, each panel being on its own scale. The columns and the dots are one path a
 * hue, the rings one, however many there are. The axis reads each point's name in its
 * short numeric form at as many points as have room: a quota week by its number and the day it
 * starts on, a day with its weekday, an hour, an item in order by its day; a name the same as the
 * last one read is left out. The running quota week is hatched where time falls on the axis, which it
 * does not on a weekday's or an hour's, whose values come round again. The markers stand at their
 * moments, their labels over the plot (`series-markers.ts`). A marked point stands on the marks' tint.
 * What holds the focus has its ring and its label (`series-focus.ts`), and its name on the axis is told
 * apart. Between the axis and its names lies the strip of the points' events, on a line alone, its room
 * kept until they have come (`series-events.ts`).
 *
 * A view with no point has its panels' headings alone, one under the other.
 */

import type { components } from '@/lib/api/generated/types';
import type { Measure } from './clip';
import { axisDay, wall } from './dates';
import { weekWords, type Words } from './describe';
import { figure, multiple } from './figures';
import { valueFill } from './palette';
import { kindOf, type Draws } from './series-draws';
import { stripMarks, stripRoom, type SeriesEvents, type StripMarks } from './series-events';
import { FOCUS_RADIUS, focusLabels, type FocusLabel } from './series-focus';
import { drawnMarkers, type MarkerMark } from './series-markers';
import { placing } from './series-place';
import type { ViewState } from './state';
import { hourWords, readBound, startedWords, WEEKDAYS, weekdayOf } from './time';

export type Series = components['schemas']['SeriesResponseSchema.7edbcdf'];
type Point = Series['points'][number];
type Panel = Series['measures'][number];

/** The plot's sides: the scales' figures at its left. */
const LEFT = 74;
const RIGHT = 18;
/** Over the first panel, the running week's words and the markers' labels. */
const TOP = 30;
/** A panel's heading, with the room under the panel above it. */
const HEAD = 36;
/** A heading's top and its extent's, over its panel's. */
const HEAD_OVER = 22;
const SLOT_OVER = 24;
/** The panels' height together, and one's least and most. */
const PANELS = 560;
const LEAST = 110;
const MOST = 280;
/** Under the axis and its strip: the axis' names and what it is. */
const FOOT = 40;
/** The scale's room over the largest figure. */
const HEADROOM = 1.08;
/** The part of a point's place its columns take, up to the widest, and the part its items stand in. */
const COLUMN = 0.72;
const WIDEST = 60;
const ITEMS = 0.76;
/** An item's dot, and an outlier's ring. */
const ITEM_RADIUS = 2.4;
const RING_RADIUS = 7;
/** The least the band spans at a dot that stands alone in it. */
const LONE_BAND = 4;
/** The least from one name on the axis to the next, and the gap between two. */
const NAME_STEP = 78;
const NAME_GAP = 10;
/** The text's sizes (dashboard.css, `.serieschart`). */
const NAME_SIZE = 10.5;
const RUNNING_SIZE = 11;
/** The room round the running week's words. */
const LABEL_GAP = 4;

/** A column or a dot no color fills. */
const PLAIN = 'var(--series-0)';

/** The marks of one hue, as one path. */
export interface Fill {
  fill: string;
  /** The color's value they are of, by its place among them; none for the plain ones. */
  value: number | null;
  d: string;
}

/** A dot drawn: its middle, its hue, and which point it is of, or in a panel of items which item. */
export interface Dot {
  at: number;
  x: number;
  y: number;
  fill: string;
}

export interface PanelMarks {
  /** What it is drawn as: columns, a dot a point, or its items' dots. */
  kind: Panel['kind'];
  top: number;
  height: number;
  /** Its heading's top, and the extent its heading is dragged between. */
  headTop: number;
  slot: { top: number; height: number };
  /** The scale's lines, from 0 up, each with its figure. */
  scale: { y: number; words: string }[];
  /** The band, an area, and the rolling median through it; none where it draws none. */
  band: string | null;
  rolling: string | null;
  columns: Fill[];
  /** The line that joins its points over time; none in order, or where it draws columns or items. */
  line: string | null;
  dots: Fill[];
  /** Those dots each at its place, `radius` their size. */
  places: Dot[];
  radius: number;
  /** The peers' median: its height and its name. */
  median: { y: number; words: string } | null;
  /** The outliers' rings. */
  rings: string | null;
  /** The rings of what holds the focus, and its labels. */
  focusRings: string | null;
  focusLabels: FocusLabel[];
}

export interface SeriesLayout {
  width: number;
  height: number;
  /** The plot's sides, its top and its bottom, the axis, and the foot of what the pointer reads: the axis, or the events' strip under it. */
  left: number;
  right: number;
  top: number;
  bottom: number;
  foot: number;
  /** From one point to the next. */
  step: number;
  /** The marked points' stretches of the axis. */
  marked: { x: number; width: number }[];
  /** The running quota week's stretch, its words and its title; none where it is not on the axis. */
  running: { x: number; width: number; labelX: number; words: string; title: string } | null;
  markers: MarkerMark[];
  panels: PanelMarks[];
  /** The events' strip; none where the axis is no line, and until they have come. */
  strip: StripMarks | null;
  /** The points named on the axis. */
  names: { x: number; words: string; focus: boolean }[];
  /** What the axis is. */
  caption: string;
}

interface Options {
  width: number;
  measure: Measure;
  words: Pick<Words, 'dimensions' | 'time'>;
  now: Date;
  /** The events of its points; none where its axis is no line. */
  events: SeriesEvents | null;
  /** What is drawn of the series, its kinds of marker and of event, and whether its figures read in multiples of their medians. */
  draws: Draws;
  markers: ViewState['markers'];
  eventKinds: ViewState['events'];
  relative: boolean;
  /** The focus's name; none in a view opened on none. */
  focus: string | null;
  /** The locale the axis' days are written in; the browser's where none is given. */
  locale?: string;
}

/** A coordinate as a path writes it, to a hundredth of a pixel. */
const px = (value: number) => Math.round(value * 100) / 100;

/** The paths of the marks gathered by hue, in the color's order, the plain ones last. */
class Fills {
  private readonly paths: string[][];
  private readonly plain: string[] = [];
  private readonly hues: readonly string[];

  constructor(hues: readonly string[]) {
    this.hues = hues;
    this.paths = hues.map(() => []);
  }

  /** Its hue, the plain one for none. */
  of(value: number | null): string {
    return value === null ? PLAIN : this.hues[value];
  }

  add(value: number | null, d: string): void {
    (value === null ? this.plain : this.paths[value]).push(d);
  }

  drawn(): Fill[] {
    return [...this.hues.map((fill, value) => ({ fill, value, d: this.paths[value].join('') })), { fill: PLAIN, value: null, d: this.plain.join('') }].filter((each) => each.d !== '');
  }
}

/** The figures a panel's scale reads: 0, half of its largest and its largest, whole ones where it counts. */
function scaleOf(panel: Panel, most: number, relative: boolean): number[] {
  const whole = !relative && panel.format === 'count' && (panel.aggregate === 'count' || panel.aggregate === 'sum');
  if (!whole) return [0, most / 2, most];
  return most < 2 ? [0, most] : [0, Math.round(most / 2), most];
}

/** What a panel draws at one place: a point's figure, or an item's within its point. */
interface Mark {
  x: number;
  /** The width it has to itself. */
  room: number;
  value: number | null;
  /** Its hue, by its place in the color; an item takes none. */
  color: number | null;
  focus: boolean;
  /** The band joins the marks of one run: a point's items, or all the points. */
  run: number;
}

/** The marks of the answer's measure `j`, in the order of its band: the points, `step` apart, or its items, those of a point side by side in its place. */
function marksOf({ points, measures }: Series, j: number, kind: Panel['kind'], step: number): Mark[] {
  if (kind !== 'items') return points.map((point, index) => ({ x: LEFT + (index + 0.5) * step, room: ITEMS * step, value: point.values[j], color: point.color, focus: point.focus, run: 0 }));
  const items = measures[j].dots ?? [];
  const held = new Map<number, number>();
  for (const { point } of items) held.set(point, (held.get(point) ?? 0) + 1);
  const placed = new Map<number, number>();
  return items.map(({ point, value, focus }) => {
    const before = placed.get(point) ?? 0;
    placed.set(point, before + 1);
    const room = (ITEMS * step) / held.get(point)!;
    return { x: LEFT + (point + (1 - ITEMS) / 2) * step + (before + 0.5) * room, room, value, color: null, focus, run: point };
  });
}

const circle = (x: number, y: number, radius: number) => `M${px(x - radius)},${px(y)}a${radius},${radius} 0 1,0 ${2 * radius},0a${radius},${radius} 0 1,0 ${-2 * radius},0`;

const joined = (places: readonly (readonly [number, number])[]) => places.map(([x, y]) => `${px(x)},${px(y)}`).join('L');

/** The band at `marks`, an area over each of its stretches and the rolling median through it; a mark alone in its stretch has it across its room. */
function bandOf(marks: readonly Mark[], band: NonNullable<Panel['band']>, y: (value: number) => number): { area: string; median: string } | null {
  const stretches: { x: number; first: number; median: number; third: number }[][] = [];
  marks.forEach((mark, at) => {
    const quartiles = band[at];
    if (quartiles === null) return;
    const follows = at > 0 && band[at - 1] !== null && marks[at - 1].run === mark.run;
    if (!follows) stretches.push([]);
    const [first, median, third] = [quartiles.first, quartiles.median, quartiles.third].map(y);
    const ends = marks[at + 1]?.run !== mark.run || band[at + 1] === null;
    const half = Math.max(mark.room, LONE_BAND) / 2;
    for (const x of follows || !ends ? [mark.x] : [mark.x - half, mark.x + half]) stretches.at(-1)!.push({ x, first, median, third });
  });
  if (stretches.length === 0) return null;
  return {
    area: stretches.map((stretch) => `M${joined([...stretch.map(({ x, third }) => [x, third] as const), ...stretch.map(({ x, first }) => [x, first] as const).reverse()])}Z`).join(''),
    median: stretches.map((stretch) => `M${joined(stretch.map(({ x, median }) => [x, median] as const))}`).join(''),
  };
}

interface PanelRoom {
  top: number;
  height: number;
  /** The plot's right side. */
  right: number;
  /** From one point to the next. */
  step: number;
}

/** A panel's scale in its room. */
interface PanelScale {
  /** The largest figure it holds. */
  most: number;
  /** How tall a figure stands on it, and where. */
  high: (value: number) => number;
  y: (value: number) => number;
}

/** The scale of a panel that draws `marks`: it holds all the panel can draw, so that a part turned on or off leaves the rest in place. Nothing above zero: a scale of one unit. */
function panelScale({ median, band }: Panel, marks: readonly Mark[], { top, height }: PanelRoom): PanelScale {
  const most = Math.max(0, median ?? 0, ...marks.map(({ value }) => value ?? 0), ...(band ?? []).map((quartiles) => quartiles?.third ?? 0)) || 1;
  const high = (value: number) => (value / (most * HEADROOM)) * height;
  return { most, high, y: (value) => top + height - high(value) };
}

/** The columns of the answer's measure `j` at `marks`, a point's stacked by the color from the panel's foot up. */
function columnsOf({ points }: Series, j: number, marks: readonly Mark[], { top, height, step }: PanelRoom, { high }: PanelScale, hues: readonly string[]): Fill[] {
  const columns = new Fills(hues);
  const width = px(Math.max(1, Math.min(step * COLUMN, WIDEST)));
  marks.forEach(({ x: middle, value }, index) => {
    if (value === null || value <= 0) return;
    const split = (points[index].split?.[j] ?? []).flatMap((amount, at): [number | null, number][] => (amount > 0 ? [[at, amount]] : []));
    const x = px(middle - width / 2);
    let foot = top + height;
    for (const [at, amount] of split.length > 0 ? split : [[null, value] as const]) {
      const tall = Math.max(high(amount), 0.5);
      foot -= tall;
      columns.add(at, `M${x},${px(foot)}h${width}v${px(tall)}h-${width}z`);
    }
  });
  return columns.drawn();
}

/** The dots of `marks`, each `radius` in size and in its hue: every one, the outliers' or none, as `which` says, and the focus's whichever are. */
function dotsOf(marks: readonly Mark[], which: Draws['dots'], outliers: ReadonlySet<number>, { y }: PanelScale, radius: number, hues: readonly string[]): Pick<PanelMarks, 'dots' | 'places'> {
  const dots = new Fills(hues);
  const places: Dot[] = [];
  marks.forEach(({ x, value, color, focus }, at) => {
    if (value === null || !(which === 'all' || (which === 'out' && outliers.has(at)) || focus)) return;
    dots.add(color, circle(x, y(value), radius));
    places.push({ at, x, y: y(value), fill: dots.of(color) });
  });
  return { dots: dots.drawn(), places };
}

/** The line that joins `marks`; none through fewer than two. */
function lineOf(marks: readonly Mark[], { y }: PanelScale): string | null {
  const valued = marks.flatMap(({ x, value }) => (value === null ? [] : [[x, y(value)] as const]));
  return valued.length > 1 ? `M${joined(valued)}` : null;
}

/** The rings of the outliers among `marks`; none where there is none. */
function ringsOf(marks: readonly Mark[], outliers: ReadonlySet<number>, { y }: PanelScale): string | null {
  const rings = marks.map(({ x, value }, at) => (value !== null && outliers.has(at) ? circle(x, y(value), RING_RADIUS) : '')).join('');
  return rings === '' ? null : rings;
}

/** The rings of what holds the focus among `marks`, and its labels where it is named. */
function focusOf(marks: readonly Mark[], median: number | null, { top, right }: PanelRoom, { y }: PanelScale, { focus: name, measure }: Options): Pick<PanelMarks, 'focusRings' | 'focusLabels'> {
  const held = marks.flatMap(({ x, value, focus }) => (focus && value !== null ? [{ x, y: y(value), value }] : []));
  return {
    focusRings: held.length === 0 ? null : held.map(({ x, y: at }) => circle(x, at, FOCUS_RADIUS)).join(''),
    focusLabels: name === null ? [] : focusLabels(held, { name, median }, { left: LEFT, right, top }, measure),
  };
}

/** The panel of the answer's measure `j` in its room. */
function panelOf(series: Series, j: number, room: PanelRoom, options: Options, hues: readonly string[]): PanelMarks {
  const { top, height, step } = room;
  const { draws, relative } = options;
  const panel = series.measures[j];
  const { median } = panel;
  const kind = kindOf(panel, draws);
  const marks = marksOf(series, j, kind, step);
  const scale = panelScale(panel, marks, room);
  const { y } = scale;
  const by = relative && median !== null && median !== 0 ? median : null;
  const words = (value: number) => (by === null ? figure(panel.format, value) : multiple(value / by));
  const radius = kind === 'items' ? ITEM_RADIUS : px(Math.max(2.2, Math.min(4, step / 3)));
  const outliers = new Set(panel.outliers);
  const band = panel.band === null ? null : bandOf(marks, panel.band, y);
  return {
    kind,
    top,
    height,
    headTop: top - HEAD_OVER,
    slot: { top: top - SLOT_OVER, height: height + SLOT_OVER },
    scale: scaleOf(panel, scale.most, by !== null).map((value) => ({ y: px(y(value)), words: value === 0 ? '0' : words(value) })),
    band: draws.band && band !== null ? band.area : null,
    rolling: draws.med && band !== null ? band.median : null,
    columns: kind === 'column' ? columnsOf(series, j, marks, room, scale, hues) : [],
    line: kind === 'point' && series.presentation === 'time' ? lineOf(marks, scale) : null,
    ...(kind === 'column' ? { dots: [], places: [] } : dotsOf(marks, draws.dots, outliers, scale, radius, hues)),
    radius,
    median: draws.med && median !== null ? { y: px(y(median)), words: by === null ? 'median' : '1×' } : null,
    rings: draws.dots === 'none' ? null : ringsOf(marks, outliers, scale),
    ...focusOf(marks, median, room, scale, options),
  };
}

/** A point's name on the axis, a day in its short numeric form. */
function nameOf(series: Series, point: Point, { words, locale }: Options): string {
  if (point.axis !== null) return axisDay(wall(new Date(point.axis), series.zone), locale);
  switch (series.by.key) {
    case 'qweek': {
      const start = point.starts_at!;
      const week = words.time?.quota_weeks?.find((each) => Date.parse(each.starts_at) === Date.parse(start))?.week;
      const day = axisDay(wall(new Date(start), series.zone), locale);
      return week == null ? `Week of ${day}` : `Week ${week} · ${day}`;
    }
    case 'day': {
      const day = readBound(String(point.key));
      return `${WEEKDAYS[weekdayOf(day)]} ${axisDay(day, locale)}`;
    }
    case 'hod':
      return hourWords(String(point.key));
    default:
      return point.label ?? String(point.key);
  }
}

/** The points named: one in so many as leaves each name its room, none that repeats the last or runs off the chart. */
function namesOf(series: Series, step: number, options: Options): SeriesLayout['names'] {
  const wide = (words: string) => options.measure(words, NAME_SIZE, 400);
  const each = series.points.map((point) => nameOf(series, point, options));
  const widest = Math.max(0, ...[...new Set(each)].map(wide));
  const every = Math.max(1, Math.ceil(Math.max(NAME_STEP, widest + NAME_GAP) / step));
  const names: SeriesLayout['names'] = [];
  each.forEach((words, index) => {
    const x = LEFT + (index + 0.5) * step;
    if (index % every === 0 && words !== names.at(-1)?.words && x + wide(words) / 2 <= options.width) names.push({ x: px(x), words, focus: series.points[index].focus });
  });
  return names;
}

/** The running quota week's stretch of the axis: from its start, or the axis' where that begins inside it, to its end; none once it has ended. */
function runningOf(series: Series, step: number, { width, measure, words, now }: Options): SeriesLayout['running'] {
  const week = words.time?.quota_weeks?.find((each) => each.running);
  if (week === undefined || Date.parse(week.ends_at) <= now.getTime()) return null;
  const place = placing(series);
  const starts = Date.parse(week.starts_at);
  const ends = Date.parse(week.ends_at);
  const first = series.points[0].starts_at;
  const from = place(starts) ?? (first !== null && Date.parse(first) >= starts ? 0 : null);
  if (from === null) return null;
  const x = LEFT + from * step;
  const elapsed = Math.round(((now.getTime() - starts) / (ends - starts)) * 100);
  const said = `Week ${weekWords(week.starts_at, words)} · ${elapsed}% elapsed`;
  return {
    x: px(x),
    width: px(Math.max((place(ends) ?? series.points.length) * step + LEFT - x, 2)),
    labelX: px(Math.max(LEFT, Math.min(x + LABEL_GAP, width - RIGHT - measure(said, RUNNING_SIZE, 400)))),
    words: said,
    title: `The running quota week, since ${startedWords(week.starts_at, series.zone, now)}, ${elapsed}% elapsed`,
  };
}

/** The marks of `series` at a width, 320 px at the least. */
export function layOutSeries(series: Series, given: Options): SeriesLayout {
  const options = { ...given, width: Math.max(given.width, 320) };
  const { width } = options;
  const { points, measures, by } = series;
  const empty = points.length === 0;
  const right = width - RIGHT;
  const step = (right - LEFT) / Math.max(points.length, 1);
  const top = empty ? 0 : TOP;
  const height = empty ? 0 : Math.max(LEAST, Math.min(MOST, Math.floor(PANELS / measures.length)));
  const bottom = top + measures.length * (height + HEAD) + 2;
  const foot = empty ? bottom : bottom + stripRoom(options.events);
  const hues = (series.color?.values ?? []).map((value, index) => valueFill(value.others, index));
  const running = empty ? null : runningOf(series, step, options);
  const said = running === null ? null : ([running.labelX - LABEL_GAP, running.labelX + options.measure(running.words, RUNNING_SIZE, 400) + LABEL_GAP] as const);
  return {
    width,
    height: empty ? bottom : foot + FOOT,
    left: empty ? 0 : LEFT,
    right,
    top,
    bottom,
    foot,
    step,
    marked: points.flatMap((point, index) => (point.marked ? [{ x: px(LEFT + index * step), width: px(step) }] : [])),
    running,
    markers: drawnMarkers(series, options.markers, { left: LEFT, step, top, width, running: said }, options.words, options.measure),
    panels: measures.map((_, j) => panelOf(series, j, { top: top + j * (height + HEAD) + HEAD, height, right, step }, options, hues)),
    strip: stripMarks(options.events, series, options.eventKinds, { left: LEFT, right, step, axis: bottom }, options.measure),
    names: namesOf(series, step, options),
    caption: `${by.label}${series.presentation === 'order' ? ' →' : ''}`,
  };
}
