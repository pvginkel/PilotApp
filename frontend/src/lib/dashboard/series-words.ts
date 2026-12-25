/**
 * What a series says of itself in words (F164.2; the mockup's `series.js`, `panel`'s head): beside a
 * panel's title its measure on All, the median and the peers it is over, the items it draws as dots,
 * and the items the band reads and from which on it draws, or that it is withheld and where it would
 * start; under the chart, past the dots answered, how many there are. The figures are the measure's
 * own under Relative too. Pure, with no DOM; the nouns are the catalogue's.
 */

import type { Words } from './describe';
import { figure, whole } from './figures';
import { kindOf, type Draws } from './series-draws';
import type { Series } from './series-layout';

type Nouns = Pick<Words, 'dimensions' | 'measures'>;
type Panel = Series['measures'][number];

/** "1st", "2nd", "13th". */
function ordinal(value: number): string {
  const teen = value % 100 >= 11 && value % 100 <= 13;
  return `${whole(value)}${(teen ? undefined : ['st', 'nd', 'rd'][(value % 10) - 1]) ?? 'th'}`;
}

/** What the points of a series in order are, one and many of them: the things of the part its order is of; none over time. */
export function orderedNoun({ by }: Series, words: Pick<Words, 'dimensions'>) {
  const part = (key: string | null | undefined) => words.dimensions?.dimensions?.find((dimension) => dimension.key === key);
  return part(part(by.key)?.base);
}

/** `count` of what a panel's marks are: the items of its grain, or the series' own along an order. */
function counted(series: Series, panel: Panel, count: number, words: Nouns): string {
  const noun = panel.kind === 'items' ? words.measures?.grains?.find((grain) => grain.key === panel.grain) : orderedNoun(series, words);
  return `${whole(count)} ${(count === 1 ? noun?.one : noun?.many) ?? (count === 1 ? 'point' : 'points')}`;
}

/** What the band, with the rolling median, reads and where it starts; none where neither is drawn, or no value is there to draw it at. */
function bandWords(series: Series, panel: Panel, count: number, draws: Draws, words: Nouns): string | null {
  const { band, before } = panel;
  if (band === null || count === 0 || !(draws.med || draws.band)) return null;
  const { roll } = series;
  const ahead = before === 0 ? '' : `, warmed up on ${whole(before)} before the first drawn`;
  const from = band.findIndex((quartiles) => quartiles !== null);
  if (from < 0) return `${draws.band ? 'band' : 'rolling median'} withheld: ${counted(series, panel, count, words)}${ahead}, drawn from the ${ordinal(roll.before + 1 - before)} on`;
  const what = draws.band ? `band: ${draws.med ? 'rolling median and ' : ''}IQR` : 'rolling median';
  return `${what} of the previous ${counted(series, panel, roll.read, words)}${ahead}, from the ${from === 0 ? 'first' : ordinal(from + 1)} on`;
}

/** What panel `j` of `series` says beside its title. */
export function panelWords(series: Series, j: number, draws: Draws, words: Nouns): string {
  const panel = series.measures[j];
  const kind = kindOf(panel, draws);
  const count = kind === 'items' ? (panel.dots?.length ?? 0) : series.points.filter((point) => point.values[j] !== null).length;
  const marks = counted(series, panel, count, words);
  const drawn = { all: kind === 'items' ? `${marks} as dots` : null, out: `${marks}, the outliers alone as dots`, none: kind === 'items' ? `${marks}, no dots` : null };
  return [
    `All ${figure(panel.format, series.all.values[j])}`,
    panel.median === null ? 'no median' : `median ${figure(panel.format, panel.median)} over ${panel.over}`,
    kind === 'column' || count === 0 ? null : drawn[draws.dots],
    bandWords(series, panel, count, draws, words),
  ]
    .filter((each) => each !== null)
    .join(' · ');
}

/** For each panel that draws fewer dots than there are, how many there are; `names` the measures'. */
export const dotsCut = (series: Series, names: readonly string[]): string[] =>
  series.measures.flatMap(({ dots, total_dots: total }, j) =>
    dots !== null && total !== null && total > dots.length ? [`The latest ${whole(dots.length)} of ${whole(total)} dots of ${names[j]}`] : [],
  );
