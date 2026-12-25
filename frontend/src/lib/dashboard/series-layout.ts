/**
 * The geometry of a view in order or over time (F163.3, F164.1), the mockup's `series.js` carried
 * over with no DOM in it: from an answer and a width to the marks of its plot, which
 * `series-paint.ts` puts on the page by hand.
 *
 * A panel per measure, under each other over one axis of the answer's points, the earliest first,
 * each on its own scale: a sum or a count a column a point, stacked by the color; any other measure
 * a dot a point in its largest color value's hue, joined by a line over time. The columns and the
 * dots are one path a hue, however many points there are. The axis reads each point's name in its
 * short numeric form at as many points as have room: a quota week by its number and the day it
 * starts on, a day with its weekday, an hour, an item in order by its day; a name the same as the
 * last one read is left out. The running quota week is hatched where time falls on the axis, which it
 * does not on a weekday's or an hour's, whose values come round again. A marked point stands on the
 * marks' tint.
 *
 * A view with no point has its panels' headings alone, one under the other.
 */

import type { components } from '@/lib/api/generated/types';
import type { Measure } from './clip';
import { axisDay, wall } from './dates';
import { weekWords, type Words } from './describe';
import { figure } from './figures';
import { valueFill } from './palette';
import { readBound, startedWords, WEEKDAYS, weekdayOf } from './time';

export type Series = components['schemas']['SeriesResponseSchema.7edbcdf'];
type Point = Series['points'][number];
type Panel = Series['measures'][number];

/** The plot's sides: the scales' figures at its left. */
const LEFT = 74;
const RIGHT = 18;
/** Over the first panel, the running week's words. */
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
/** Under the axis: its names and what it is. */
const FOOT = 40;
/** The scale's room over the largest figure. */
const HEADROOM = 1.08;
/** The least from one name on the axis to the next, and the gap between two. */
const NAME_STEP = 78;
const NAME_GAP = 10;
/** The text's sizes (dashboard.css, `.serieschart`). */
const NAME_SIZE = 10.5;
const RUNNING_SIZE = 11;

/** A column or a dot no color fills. */
const PLAIN = 'var(--series-0)';

/** The marks of one hue, as one path. */
export interface Fill {
  fill: string;
  d: string;
}

export interface PanelMarks {
  top: number;
  height: number;
  /** Its heading's top, and the extent its heading is dragged between. */
  headTop: number;
  slot: { top: number; height: number };
  /** The scale's lines, from 0 up, each with its figure. */
  scale: { y: number; words: string }[];
  columns: Fill[];
  /** The line that joins its points over time; none in order, or where it draws columns. */
  line: string | null;
  dots: Fill[];
}

export interface SeriesLayout {
  width: number;
  height: number;
  /** The plot's sides, and its top and its bottom, the axis. */
  left: number;
  right: number;
  top: number;
  bottom: number;
  /** The marked points' stretches of the axis. */
  marked: { x: number; width: number }[];
  /** The running quota week's stretch, its words and its title; none where it is not on the axis. */
  running: { x: number; width: number; labelX: number; words: string; title: string } | null;
  panels: PanelMarks[];
  /** The points named on the axis. */
  names: { x: number; words: string }[];
  /** What the axis is. */
  caption: string;
}

interface Options {
  width: number;
  measure: Measure;
  words: Pick<Words, 'time'>;
  now: Date;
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

  add(value: number | null, d: string): void {
    (value === null ? this.plain : this.paths[value]).push(d);
  }

  drawn(): Fill[] {
    return [...this.hues.map((fill, value) => ({ fill, d: this.paths[value].join('') })), { fill: PLAIN, d: this.plain.join('') }].filter((each) => each.d !== '');
  }
}

/** The figures a panel's scale reads: 0, half of its largest and its largest, whole ones where it counts. */
function scaleOf(panel: Panel, most: number): number[] {
  const whole = panel.format === 'count' && (panel.aggregate === 'count' || panel.aggregate === 'sum');
  if (!whole) return [0, most / 2, most];
  return most < 2 ? [0, most] : [0, Math.round(most / 2), most];
}

/** The panel of the answer's measure `j`, `height` high under `top`, its points `step` apart. */
function panelOf(series: Series, j: number, top: number, height: number, step: number, hues: readonly string[]): PanelMarks {
  const { points } = series;
  const panel = series.measures[j];
  const values = points.map((point) => point.values[j]);
  // Nothing above zero: a scale of one unit.
  const most = Math.max(0, ...values.map((value) => value ?? 0)) || 1;
  const high = (value: number) => (value / (most * HEADROOM)) * height;
  const y = (value: number) => top + height - high(value);
  const middle = (index: number) => LEFT + (index + 0.5) * step;
  const columns = new Fills(hues);
  const dots = new Fills(hues);
  let line: string | null = null;
  if (panel.kind === 'column') {
    const width = px(Math.max(1, Math.min(step * 0.72, 60)));
    points.forEach((point, index) => {
      const value = values[index];
      if (value === null || value <= 0) return;
      const split = (point.split?.[j] ?? []).flatMap((amount, at): [number | null, number][] => (amount > 0 ? [[at, amount]] : []));
      const x = px(middle(index) - width / 2);
      let foot = top + height;
      for (const [at, amount] of split.length > 0 ? split : [[null, value] as const]) {
        const tall = Math.max(high(amount), 0.5);
        foot -= tall;
        columns.add(at, `M${x},${px(foot)}h${width}v${px(tall)}h-${width}z`);
      }
    });
  } else {
    const radius = px(Math.max(2.2, Math.min(4, step / 3)));
    const drawn = points.flatMap((point, index) => (values[index] === null ? [] : [{ x: px(middle(index)), y: px(y(values[index])), color: point.color }]));
    if (series.presentation === 'time' && drawn.length > 1) line = `M${drawn.map((dot) => `${dot.x},${dot.y}`).join('L')}`;
    for (const dot of drawn) dots.add(dot.color, `M${px(dot.x - radius)},${dot.y}a${radius},${radius} 0 1,0 ${2 * radius},0a${radius},${radius} 0 1,0 ${-2 * radius},0`);
  }
  return {
    top,
    height,
    headTop: top - HEAD_OVER,
    slot: { top: top - SLOT_OVER, height: height + SLOT_OVER },
    scale: scaleOf(panel, most).map((value) => ({ y: px(y(value)), words: value === 0 ? '0' : figure(panel.format, value) })),
    columns: columns.drawn(),
    line,
    dots: dots.drawn(),
  };
}

const pad = (value: number) => String(value).padStart(2, '0');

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
      return `${pad(Number(point.key))}:00`;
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
    if (index % every === 0 && words !== names.at(-1)?.words && x + wide(words) / 2 <= options.width) names.push({ x: px(x), words });
  });
  return names;
}

/**
 * Where the moment `at` falls on the axis, in points from its start, a point's middle at its place
 * and a half: over time within the point that holds it, or at the start of the next one; in order at
 * the first point no earlier. None past the axis' ends, and where no time falls on it.
 */
function placeOf(series: Series, at: number): number | null {
  if (series.presentation === 'order') {
    const index = series.points.findIndex((point) => point.axis !== null && Date.parse(point.axis) >= at);
    return index < 0 ? null : index;
  }
  for (const [index, point] of series.points.entries()) {
    if (point.starts_at === null || point.ends_at === null) return null;
    const start = Date.parse(point.starts_at);
    const end = Date.parse(point.ends_at);
    if (at < start) return index === 0 ? null : index;
    if (at < end) return index + (at - start) / (end - start);
  }
  return null;
}

/** The running quota week's stretch of the axis: from its start, or the axis' where that begins inside it, to its end; none once it has ended. */
function runningOf(series: Series, step: number, { width, measure, words, now }: Options): SeriesLayout['running'] {
  const week = words.time?.quota_weeks?.find((each) => each.running);
  if (week === undefined || Date.parse(week.ends_at) <= now.getTime()) return null;
  const starts = Date.parse(week.starts_at);
  const ends = Date.parse(week.ends_at);
  const first = series.points[0].starts_at;
  const from = placeOf(series, starts) ?? (first !== null && Date.parse(first) >= starts ? 0 : null);
  if (from === null) return null;
  const x = LEFT + from * step;
  const elapsed = Math.round(((now.getTime() - starts) / (ends - starts)) * 100);
  const said = `Week ${weekWords(week.starts_at, words)} · ${elapsed}% elapsed`;
  return {
    x: px(x),
    width: px(Math.max((placeOf(series, ends) ?? series.points.length) * step + LEFT - x, 2)),
    labelX: px(Math.max(LEFT, Math.min(x + 4, width - RIGHT - measure(said, RUNNING_SIZE, 400)))),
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
  const hues = (series.color?.values ?? []).map((value, index) => valueFill(value.others, index));
  return {
    width,
    height: empty ? bottom : bottom + FOOT,
    left: empty ? 0 : LEFT,
    right,
    top,
    bottom,
    marked: points.flatMap((point, index) => (point.marked ? [{ x: px(LEFT + index * step), width: px(step) }] : [])),
    running: empty ? null : runningOf(series, step, options),
    panels: measures.map((_, j) => panelOf(series, j, top + j * (height + HEAD) + HEAD, height, step, hues)),
    names: namesOf(series, step, options),
    caption: `${by.label}${series.presentation === 'order' ? ' →' : ''}`,
  };
}
