/**
 * What the pointer reads off a series (F164.3; the mockup's `series.js`, `crosshair` and `readout`),
 * from its geometry: the point whose place it is in, and the dot it is on, the point's own in a panel
 * of points, the nearest one drawn in a panel of items. Its panel names the point, a quota week by its
 * number and its start, a day with its weekday, an item in order with its place on the axis; then each
 * measure's figure there, its multiple of the median and its n, the part a mark in the scope holds
 * with its share, and the rolling median with its quartiles; then the point's events
 * (`series-events.ts`); the item under the pointer; what a click does; and the point's markers, the
 * first six of them. A point and an item that hold the focus are named after its ring. Pure, with no
 * DOM.
 */

import { dayTime } from './dates';
import { valueName, weekWords, type Words } from './describe';
import { figure, multiple, percent, whole } from './figures';
import { RING } from './focus';
import type { CrossLine, Spot, TipLine } from './pointer';
import type { Dot, Series, SeriesLayout } from './series-layout';
import { dayWords, hourWords, readBound, WEEKDAYS, weekdayOf } from './time';

type Panel = Series['measures'][number];
type Point = Series['points'][number];
type Item = NonNullable<Panel['dots']>[number];
type Quartiles = NonNullable<Panel['band']>[number];

/** Past a panel's top and foot the pointer still reads its dots; the farthest an item's dot is read from. */
const PAST = 4;
const NEAR = 9;

/** The markers of a point its panel names, a week holding a dozen. */
const NAMED = 6;

/** What is under the pointer: the point, by its place, and the dot of the panel `panel` it is on. */
interface SeriesHit {
  point: number;
  dot: (Dot & { panel: number }) | null;
}

/** What of a series of `count` points is at `spot`. */
export function seriesUnder({ left, step, panels }: SeriesLayout, count: number, { x, y }: Spot): SeriesHit {
  const point = Math.max(0, Math.min(count - 1, Math.floor((x - left) / step)));
  const panel = panels.findIndex(({ top, height }) => y >= top - PAST && y <= top + height + PAST);
  if (panel < 0) return { point, dot: null };
  const { kind, places } = panels[panel];
  if (kind !== 'items') {
    const own = places.find(({ at }) => at === point);
    return { point, dot: own === undefined ? null : { ...own, panel } };
  }
  let near: Dot | null = null;
  let least = NEAR;
  for (const dot of places) {
    const away = Math.hypot(dot.x - x, dot.y - y);
    if (away < least) [near, least] = [dot, away];
  }
  return { point, dot: near === null ? null : { ...near, panel } };
}

/** The item whose dot the pointer is on; none on a point's own dot, and off the dots. */
export const itemUnder = ({ measures }: Series, { dot }: SeriesHit): Item | null => (dot === null || measures[dot.panel].kind !== 'items' ? null : (measures[dot.panel].dots?.[dot.at] ?? null));

/** The crosshair at a point: one line across every panel and the events' strip. */
export const seriesCross = ({ left, step, top, foot }: SeriesLayout, { point }: SeriesHit): CrossLine[] => [{ x: left + (point + 0.5) * step, top, bottom: foot, on: true, label: null }];

/** A point's name in full. */
function pointName({ by, zone }: Series, { key, label, starts_at: starts }: Point, words: Pick<Words, 'time'>): string {
  switch (by.key) {
    case 'qweek':
      return `Week ${weekWords(starts!, words)} · ${dayTime(starts!, zone)}`;
    case 'day':
      return `${WEEKDAYS[weekdayOf(readBound(String(key)))]} ${dayWords(starts!, zone)}`;
    case 'hod':
      return hourWords(String(key));
    default:
      return label ?? String(key);
  }
}

/** The rolling median and its quartiles at a point or an item; none where the band draws none. */
const bandAt = ({ format }: Panel, quartiles: Quartiles | undefined): TipLine[] =>
  quartiles == null
    ? []
    : [{ kind: 'figure', name: 'rolling median, IQR', words: `${figure(format, quartiles.median)}, ${figure(format, quartiles.first)}–${figure(format, quartiles.third)}`, tone: 'sub' }];

const times = (value: number | null, { median }: Panel) => (value !== null && median ? ` (${multiple(value / median)})` : '');

/** The lines of the pointer's panel at `hit`; `names` the measures', `events` those of the point's events, `drills` whether a click there leads anywhere now. */
export function seriesTip(series: Series, hit: SeriesHit, names: readonly string[], words: Pick<Words, 'time'>, events: readonly TipLine[], drills: boolean): TipLine[] {
  const { measures, by, zone, presentation } = series;
  const { point: at, dot } = hit;
  const point = series.points[at];
  const lines: TipLine[] = [{ kind: 'head', words: `${point.focus ? `${RING} ` : point.marked ? '◇ ' : ''}${pointName(series, point, words)}` }];
  if (presentation === 'order' && point.axis !== null) lines.push({ kind: 'figure', name: by.label, words: dayTime(point.axis, zone) });
  measures.forEach((panel, j) => {
    const value = point.values[j];
    const marked = point.marks?.[j];
    lines.push({ kind: 'figure', name: names[j], words: `${figure(panel.format, value)}${times(value, panel)} · n ${whole(point.n[j])}` });
    if (marked && value) lines.push({ kind: 'figure', name: '◇ marked', words: `${figure(panel.format, marked)} · ${percent(marked / value)}`, tone: 'sub' });
    if (panel.kind !== 'items') lines.push(...bandAt(panel, panel.band?.[at]));
  });
  lines.push(...events);
  const item = itemUnder(series, hit);
  if (dot !== null && item !== null) {
    const panel = measures[dot.panel];
    lines.push(
      { kind: 'head', words: `${item.focus ? `${RING} ` : ''}${valueName(panel.grain!, item, zone)} — ${dayTime(item.at, zone)}`, inner: true },
      { kind: 'figure', name: panel.label, words: `${figure(panel.format, item.value)}${times(item.value, panel)}`, tone: 'on' },
      ...bandAt(panel, panel.band?.[dot.at]),
    );
    if (drills) lines.push({ kind: 'note', words: item.next === null ? 'A click reads its conversation, at this call' : 'A click opens this item' });
  } else if (drills && point.starts_at !== null) lines.push({ kind: 'note', words: 'A click sets the time to it' });
  return lines;
}

/** The panel's lines of the markers in the point at `hit`, its first six and how many more there are; none where it has none. */
export function markerLines({ markers }: SeriesLayout, { point }: SeriesHit): TipLine[] {
  const held = markers.filter((marker) => marker.point === point);
  if (held.length === 0) return [];
  return [
    { kind: 'head', words: held.length === 1 ? 'A marker' : `${whole(held.length)} markers`, inner: true },
    ...held.slice(0, NAMED).map(({ words, shift }): TipLine => ({ kind: 'marker', words, shift })),
    ...(held.length > NAMED ? [{ kind: 'note', words: `and ${whole(held.length - NAMED)} more` } as const] : []),
  ];
}
