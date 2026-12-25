/**
 * A series' geometry on the page (F163.3, F164.1), held with no page, the module being pure: from an
 * answer and a width to its plot's marks. A panel per measure over one axis, each on its own scale: a
 * column a point where the measure sums, stacked by the color, one path a hue; any other a dot a
 * point in its color's hue, joined by a line over time and not in order. The scale's figures, whole
 * ones where the measure counts. The axis' names, a day in its short numeric form as the locale
 * writes it, as many as have room, none said twice in a row or run off the chart. The running quota
 * week's stretch, over time and in order, none on an axis no time falls on. A marked point's tint, a
 * chart no narrower than 320 px, and a view with no point, which has its headings' places alone. And
 * the legend, of the first measure that stacks, else of what the dots take their color by. No
 * browser, no backend.
 */

import { expect, test } from '@playwright/test';
import type { Words } from '@/lib/dashboard/describe';
import { legendOf } from '@/lib/dashboard/legend';
import { layOutSeries, type Fill, type Series } from '@/lib/dashboard/series-layout';

type Point = Series['points'][number];
type Panel = Series['measures'][number];
type Color = NonNullable<Series['color']>;

function panel(key: string, more: Partial<Panel> = {}): Panel {
  return {
    key,
    label: key,
    format: 'usd',
    aggregate: 'sum',
    grain: null,
    median: null,
    over: null,
    refused: null,
    stand_in: null,
    stacks: false,
    kind: 'column',
    outliers: [],
    band: null,
    before: 0,
    dots: null,
    total_dots: null,
    ...more,
  };
}

const ratio = (key: string, more: Partial<Panel> = {}) => panel(key, { kind: 'point', aggregate: null, format: 'share', ...more });

function point(key: Point['key'], values: (number | null)[], more: Partial<Point> = {}): Point {
  return {
    key,
    label: null,
    at: null,
    values,
    n: values.map(() => 1),
    split: null,
    marks: null,
    marked: false,
    focus: false,
    next: null,
    conversation: null,
    color: null,
    axis: null,
    starts_at: null,
    ends_at: null,
    ...more,
  };
}

/** A quota week's point, the week that starts on Thursday `day` of November 2026 at 11:00 in Amsterdam. */
const week = (day: number, values: (number | null)[], more: Partial<Point> = {}) => {
  const start = Date.UTC(2026, 10, day, 10);
  return point(new Date(start).toISOString(), values, { starts_at: new Date(start).toISOString(), ends_at: new Date(start + 7 * 86_400_000).toISOString(), ...more });
};

/** The point of a day of November 2026 in Amsterdam. */
const day = (of: number, values: (number | null)[], more: Partial<Point> = {}) =>
  point(`2026-11-${String(of).padStart(2, '0')}`, values, {
    starts_at: new Date(Date.UTC(2026, 10, of - 1, 23)).toISOString(),
    ends_at: new Date(Date.UTC(2026, 10, of, 23)).toISOString(),
    ...more,
  });

/** A point in order, at `at`. */
const ordered = (at: string, values: (number | null)[], more: Partial<Point> = {}) => point(at, values, { axis: at, ...more });

const GRAINS = { qweek: 'Quota week', day: 'Day', weekday: 'Weekday', hod: 'Hour of day' };

function series(by: keyof typeof GRAINS | 'session_start', measures: Panel[], points: Point[], more: Partial<Series> = {}): Series {
  const order = by === 'session_start';
  return {
    address: '#dash/t=all',
    look: [],
    notes: [],
    zone: 'Europe/Amsterdam',
    window: null,
    presentation: order ? 'order' : 'time',
    by: { key: by, label: order ? 'Pilot session, in the order created' : GRAINS[by], group: order ? 'order' : 'time' },
    roll: { read: 10, before: 15 },
    measures,
    color: null,
    colored_by: null,
    all: { values: measures.map(() => 10), n: measures.map(() => 1), split: null, marks: null },
    points,
    total_points: points.length,
    off_axis: null,
    markers: [],
    ...more,
  };
}

/** Quota weeks 45 to 47 of the catalogue's, and one cut short that has no number; the 47th is running. */
const WORDS = {
  time: {
    part: 'time',
    quota_weeks: [
      { starts_at: '2026-11-19T10:00:00Z', ends_at: '2026-11-26T10:00:00Z', year: 2026, week: 47, starts_on: null, running: true },
      { starts_at: '2026-11-12T10:00:00Z', ends_at: '2026-11-19T10:00:00Z', year: 2026, week: 46, starts_on: null, running: false },
      { starts_at: '2026-11-05T10:00:00Z', ends_at: '2026-11-12T10:00:00Z', year: 2026, week: 45, starts_on: null, running: false },
      { starts_at: '2026-10-29T10:00:00Z', ends_at: '2026-11-05T10:00:00Z', year: null, week: null, starts_on: '2026-10-29', running: false },
    ],
  },
} as unknown as Pick<Words, 'time'>;

/** A chart whose points stand 100 px apart, the plot 74 px from its left and 18 px short of its right; half a week into the running one, on a text of 5 px a letter. */
const layOut = (answer: Series, { width = 92 + 100 * answer.points.length, locale = 'nl-NL', now = '2026-11-22T22:00:00Z' } = {}) =>
  layOutSeries(answer, { width, measure: (text) => text.length * 5, words: WORDS, now: new Date(now), locale });

/** The boxes of a path of columns, each as its left, its top, its width and its height. */
const boxes = ({ d }: Fill) =>
  [...d.matchAll(/M([\d.]+),([\d.]+)h([\d.]+)v([\d.]+)h-[\d.]+z/g)].map((match) => match.slice(1).map(Number));

/** The middles of a path of dots. */
const middles = ({ d }: Fill) =>
  [...d.matchAll(/M([\d.]+),([\d.]+)a([\d.]+)/g)].map((match) => [Math.round((Number(match[1]) + Number(match[3])) * 100) / 100, Number(match[2])]);

const colored = (...others: number[]): Color => ({
  key: 'source',
  label: 'Source',
  values: others.map((folded, index) => ({ key: folded > 0 ? null : `s${index}`, label: folded > 0 ? `${folded} others` : `Source ${index}`, total: index + 1, others: folded })),
});

test.describe('A panel of columns', () => {
  test('has one a point, in the middle of its place, as high as its figure on the panel’s scale, none for a point with no figure or 0', () => {
    const layout = layOut(series('qweek', [panel('cost.sum')], [week(5, [4]), week(12, [null]), week(19, [8]), week(26, [0])]));

    const [{ top, height, columns, dots, line, scale }] = layout.panels;
    expect([top, height]).toEqual([66, 280]);
    expect(columns).toHaveLength(1);
    expect(columns[0].fill).toBe('var(--series-0)');
    const [first, third, ...rest] = boxes(columns[0]);
    expect(rest).toEqual([]);
    // 60 px at the widest, in the middle of each 100 px; the largest up to the scale's top figure, the half to its middle.
    expect(first).toEqual([94, scale[1].y, 60, 129.63]);
    expect(third).toEqual([294, scale[2].y, 60, 259.26]);
    expect(scale[0].y).toBe(top + height);
    expect(scale.map(({ words }) => words)).toEqual(['0', '$4.00', '$8.00']);
    expect([dots, line]).toEqual([[], null]);
  });

  test('stacks each by the color, a path a value in its hue, the first value at the foot, the folded ones in the muted hue', () => {
    const points = [week(12, [10], { split: [[4, 0, 6]] }), week(19, [5], { split: [[0, 3, 2]] })];
    const { columns, scale, top, height } = layOut(series('qweek', [panel('cost.sum', { stacks: true })], points, { color: colored(0, 0, 3) }), { width: 292 }).panels[0];

    expect(columns.map(({ fill }) => fill)).toEqual(['var(--series-0)', 'var(--series-1)', 'var(--series-other)']);
    const [[first], [second], folded] = columns.map(boxes);
    const foot = top + height;
    expect(first[1] + first[3]).toBeCloseTo(foot, 1);
    expect(folded[0][1] + folded[0][3]).toBeCloseTo(first[1], 1);
    expect(folded[0][1]).toBeCloseTo(scale[2].y, 1);
    expect(second[1] + second[3]).toBeCloseTo(foot, 1);
    expect(folded[1][1] + folded[1][3]).toBeCloseTo(second[1], 1);
  });

  test('draws each point’s every column in as many paths as it has hues, however many the points', () => {
    const points = Array.from({ length: 2000 }, (_, index) => ordered(new Date(Date.UTC(2026, 10, 1) + index * 60_000).toISOString(), [3], { split: [[1, 2]] }));
    const { columns } = layOut(series('session_start', [panel('cost.sum', { stacks: true })], points, { color: colored(0, 0) }), { width: 900 }).panels[0];
    expect(columns).toHaveLength(2);
    expect(boxes(columns[0])).toHaveLength(2000);
    // No narrower than a pixel, however close they stand.
    expect(boxes(columns[0])[0][2]).toBe(1);
  });

  test('names whole figures on a count’s scale, and no half where the largest is 1; a measure of nothing has a scale of one unit', () => {
    const counts = panel('calls.count', { format: 'count', aggregate: 'count' });
    const words = (measure: Panel, value: number | null) => layOut(series('qweek', [measure], [week(12, [value])])).panels[0].scale.map((each) => each.words);
    expect(words(counts, 7)).toEqual(['0', '4', '7']);
    expect(words(counts, 1)).toEqual(['0', '1']);
    expect(words(panel('calls.median', { format: 'count', aggregate: 'median', kind: 'point' }), 7)).toEqual(['0', '3.5', '7']);
    expect(words(panel('cost.sum'), 0)).toEqual(['0', '$0.50', '$1.00']);
    expect(words(panel('cost.sum'), null)).toEqual(['0', '$0.50', '$1.00']);
    const { scale } = layOut(series('qweek', [counts], [week(12, [7])])).panels[0];
    // The half's figure stands at its own height, not at the middle's.
    expect(scale[1].y).toBeCloseTo(scale[0].y - ((scale[0].y - scale[2].y) * 4) / 7, 1);
  });
});

test.describe('A panel of points', () => {
  const measures = [ratio('r:overhead')];

  test('over time has a dot a point in its color’s hue, joined by a line over a point with no figure', () => {
    const points = [week(5, [0.2], { color: 1 }), week(12, [null]), week(19, [0.4], { color: 0 }), week(26, [0.1])];
    const { dots, line, columns, scale } = layOut(series('qweek', measures, points, { color: colored(0, 0) })).panels[0];

    expect(columns).toEqual([]);
    expect(dots.map(({ fill }) => fill)).toEqual(['var(--series-0)', 'var(--series-1)', 'var(--series-0)']);
    const [third, first, last] = dots.map((fill) => middles(fill)[0]);
    expect(third).toEqual([324, scale[2].y]);
    expect(first).toEqual([124, scale[1].y]);
    expect(line).toBe(`M${[first, third, last].map(([x, y]) => `${x},${y}`).join('L')}`);
    expect(scale.map(({ words }) => words)).toEqual(['0', '20%', '40%']);
  });

  test('in order has its dots and no line', () => {
    const { dots, line } = layOut(series('session_start', measures, [ordered('2026-11-02T10:00:00Z', [0.2]), ordered('2026-11-03T10:00:00Z', [0.4])])).panels[0];
    expect(dots.map(middles)[0]).toHaveLength(2);
    expect(line).toBeNull();
  });
});

test('The panels stand under each other, each its heading over it, as high as the measures leave them, on a chart no narrower than 320 px', () => {
  const heights = (count: number) => layOut(series('qweek', Array.from({ length: count }, (_, j) => panel(`m${j}`)), [week(12, Array(count).fill(1))])).panels.map(({ height }) => height);
  expect([1, 2, 4, 8].map((count) => heights(count)[0])).toEqual([280, 280, 140, 110]);

  const layout = layOut(series('qweek', [panel('cost.sum'), panel('calls.count')], [week(12, [1, 1])]), { width: 200 });
  expect([layout.width, layout.left, layout.right]).toEqual([320, 74, 302]);
  const [first, second] = layout.panels;
  expect(second.top).toBe(first.top + first.height + 36);
  expect([first.headTop, first.slot]).toEqual([first.top - 22, { top: first.top - 24, height: first.height + 24 }]);
  // Each heading's extent ends where the next one's begins, short of the gap between them.
  expect(second.slot.top - (first.slot.top + first.slot.height)).toBe(12);
  expect(layout.bottom).toBe(second.top + second.height + 2);
  expect(layout.height).toBe(layout.bottom + 40);
});

test.describe('The axis', () => {
  const names = (answer: Series, more = {}) => layOut(answer, more).names.map(({ words }) => words);
  const cost = [panel('cost.sum')];

  test('names a quota week by its number and its first day, one with no number by its day; a day by its weekday and itself; an hour; a weekday; the day and the month as the locale writes them', () => {
    const weeks = series('qweek', cost, [point('2026-10-29T10:00:00Z', [1], { starts_at: '2026-10-29T10:00:00Z', ends_at: '2026-11-05T10:00:00Z' }), week(5, [1]), week(12, [1])]);
    expect(names(weeks)).toEqual(['Week of 29-10', 'Week 45 · 5-11', 'Week 46 · 12-11']);
    expect(names(weeks, { locale: 'en-GB' })).toEqual(['Week of 29/10', 'Week 45 · 05/11', 'Week 46 · 12/11']);
    expect(names(series('day', cost, [day(12, [1]), day(13, [1])]))).toEqual(['Thu 12-11', 'Fri 13-11']);
    expect(names(series('hod', cost, [point(9, [1]), point(14, [1])]))).toEqual(['09:00', '14:00']);
    expect(names(series('weekday', cost, [point(1, [1], { label: 'Mon' }), point(5, [1], { label: 'Fri' })]))).toEqual(['Mon', 'Fri']);
    expect(layOut(weeks).caption).toBe('Quota week');
  });

  test('names an item in order by its day in the engine’s zone, a day said once in a row', () => {
    // The second is the 3rd in Amsterdam.
    const items = ['2026-11-02T10:00:00Z', '2026-11-02T23:30:00Z', '2026-11-03T10:00:00Z', '2026-11-04T10:00:00Z'].map((at) => ordered(at, [1]));
    const layout = layOut(series('session_start', cost, items));
    expect(layout.names).toEqual([
      { x: 124, words: '2-11' },
      { x: 224, words: '3-11' },
      { x: 424, words: '4-11' },
    ]);
    expect(layout.caption).toBe('Pilot session, in the order created →');
  });

  test('names as many points as leave each name its room, 78 px at the least, and none that runs off the chart', () => {
    const days = series('day', cost, Array.from({ length: 28 }, (_, index) => day(index + 1, [1])));
    const at = (width: number) => layOut(days, { width }).names.map(({ x }) => x);
    // 10 px a point: every eighth.
    expect(at(92 + 280)).toEqual([79, 159, 239, 319]);
    // 25 px a point: every fourth.
    expect(at(92 + 700)).toHaveLength(7);
    // A name of 91 px wants 101, every eleventh; the third, at 299 px, would run past the chart's edge.
    const weeks = Array.from({ length: 24 }, (_, index) => week(5 + 7 * index, [1]));
    const wide = layOutSeries(series('qweek', cost, weeks), { width: 332, measure: (text) => text.length * 7, words: { time: undefined }, now: new Date('2026-11-22T22:00:00Z'), locale: 'nl-NL' });
    expect(wide.names.map(({ x }) => x)).toEqual([79, 189]);
  });
});

test.describe('The running quota week', () => {
  const cost = [panel('cost.sum')];

  test('is hatched over its own point by the week, its words the week and how much of it has passed, inside the plot', () => {
    const { running } = layOut(series('qweek', cost, [week(12, [1]), week(19, [1])]), { width: 492 });
    expect(running).toEqual({ x: 274, width: 200, labelX: 278, words: 'Week 47 · 50% elapsed', title: 'The running quota week, since Thu 19 Nov 11:00, 50% elapsed' });
    // At the chart's right the words end with the plot.
    expect(layOut(series('qweek', cost, [week(5, [1]), week(12, [1]), week(19, [1])])).running).toMatchObject({ x: 274, width: 100, labelX: 374 - 21 * 5 });
  });

  test('is hatched by the day from the hour it starts at, and from the axis’ start where that begins inside it', () => {
    const { running } = layOut(series('day', cost, [day(18, [1]), day(19, [1]), day(21, [1])]));
    expect(running).toMatchObject({ x: 219.83, width: 154.17 });
    expect(layOut(series('day', cost, [day(20, [1]), day(21, [1])]), { width: 492 }).running).toMatchObject({ x: 74, width: 400 });
  });

  test('is hatched in order from its first item, to the axis’ end', () => {
    const items = ['2026-11-18T10:00:00Z', '2026-11-19T09:00:00Z', '2026-11-19T10:00:00Z', '2026-11-20T10:00:00Z'].map((at) => ordered(at, [1]));
    expect(layOut(series('session_start', cost, items)).running).toMatchObject({ x: 274, width: 200 });
  });

  test('is on no axis that ends before it, nor on a weekday’s or an hour’s, nor once it has ended, nor before the catalogue’s weeks have come', () => {
    expect(layOut(series('qweek', cost, [week(19, [1])]), { now: '2026-11-26T09:00:00Z' }).running).not.toBeNull();
    expect(layOut(series('qweek', cost, [week(19, [1])]), { now: '2026-11-26T10:00:00Z' }).running).toBeNull();
    expect(layOut(series('qweek', cost, [week(5, [1]), week(12, [1])])).running).toBeNull();
    expect(layOut(series('session_start', cost, [ordered('2026-11-18T10:00:00Z', [1])])).running).toBeNull();
    expect(layOut(series('weekday', cost, [point(4, [1], { label: 'Thu' })])).running).toBeNull();
    expect(layOut(series('hod', cost, [point(9, [1])])).running).toBeNull();
    expect(layOutSeries(series('qweek', cost, [week(19, [1])]), { width: 400, measure: () => 10, words: { time: undefined }, now: new Date('2026-11-22T22:00:00Z') }).running).toBeNull();
  });
});

test('A marked point has the marks’ tint over its place on the axis', () => {
  expect(layOut(series('qweek', [panel('cost.sum')], [week(5, [1]), week(12, [1], { marked: true }), week(19, [1])])).marked).toEqual([{ x: 174, width: 100 }]);
});

test('A view with no point has its headings’ places alone, one under the other', () => {
  const layout = layOut(series('qweek', [panel('cost.sum'), panel('calls.count')], []), { width: 800 });
  expect(layout.panels.map(({ headTop, slot }) => [headTop, slot.height])).toEqual([
    [14, 24],
    [50, 24],
  ]);
  expect([layout.left, layout.names, layout.marked, layout.running]).toEqual([0, [], [], null]);
  expect(layout.panels.flatMap(({ columns, dots }) => [...columns, ...dots])).toEqual([]);
});

test.describe('The legend of a series', () => {
  test('is of the first measure that stacks, each value its amount and its share of All', () => {
    const answer = series('qweek', [ratio('r:overhead'), panel('cost.sum', { stacks: true })], [week(12, [0.1, 3])], { color: colored(0, 2), all: { values: [0.1, 10], n: [1, 1], split: null, marks: null } });
    expect(legendOf(answer, ['Overhead ratio', 'Cost'])).toEqual({
      lead: 'Source, by Cost',
      values: [
        { key: 's0', fill: 'var(--series-0)', label: 'Source 0', amount: '$1.00 · 10%' },
        { key: '…', fill: 'var(--series-other)', label: '2 others', amount: '$2.00 · 20%' },
      ],
    });
  });

  test('where none stacks is of what its dots take their color by, each value’s share of the values’ whole', () => {
    const answer = series('qweek', [ratio('r:overhead')], [week(12, [0.1])], { color: colored(0, 0), colored_by: { key: 'cost.sum', label: 'Cost', format: 'usd' } });
    expect(legendOf(answer, ['Overhead ratio'])).toEqual({
      lead: 'Source: the dots by each point’s largest, by Cost',
      values: [
        { key: 's0', fill: 'var(--series-0)', label: 'Source 0', amount: '$1.00 · 33%' },
        { key: 's1', fill: 'var(--series-1)', label: 'Source 1', amount: '$2.00 · 67%' },
      ],
    });
  });

  test('says that nothing takes the color where nothing does, and is none with no color', () => {
    const answer = series('qweek', [ratio('r:overhead')], [week(12, [0.1])], { color: { ...colored(), label: 'Token kind' } });
    expect(legendOf(answer, ['Overhead ratio'])).toEqual({ lead: 'Color Token kind: no measure shown stacks.', values: [] });
    expect(legendOf(series('qweek', [panel('cost.sum')], []), ['Cost'])).toBeNull();
  });
});
