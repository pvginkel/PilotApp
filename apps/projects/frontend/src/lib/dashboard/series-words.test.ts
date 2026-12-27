/**
 * What a series says of itself in words (F164.2): beside a panel's title its measure on All, the
 * median with its peers, which dots it draws and what its band reads, or that it is withheld; and
 * under the chart, past the dots answered, how many there are.
 */

import { describe, expect, test } from 'vitest';
import type { Words } from '@/lib/dashboard/describe';
import type { Series } from '@/lib/dashboard/series-layout';
import { dotsCut, panelWords } from '@/lib/dashboard/series-words';
import { drawing, item, ordered, panel, quartiles, ratio, series, week, type Panel, type Draw } from '@/testing/dashboard-series';

describe('What a panel says of itself', () => {
  const NOUNS = {
    dimensions: { part: 'dimensions', dimensions: [{ key: 'psession', one: 'Pilot session', many: 'Pilot sessions', base: null }, { key: 'session_start', one: null, many: null, base: 'psession' }] },
    measures: { part: 'measures', grains: [{ key: 'conversation', one: 'conversation', many: 'conversations' }] },
  } as Pick<Words, 'dimensions' | 'measures'>;
  const said = (by: 'qweek' | 'session_start', measure: Panel, values: (number | null)[], { draw = {} as Partial<Draw>, words = NOUNS, ...more }: Partial<Series> & { draw?: Partial<Draw>; words?: typeof NOUNS } = {}) => {
    const answer = series(by, [measure], values.map((value, index) => (by === 'qweek' ? week(5 + 7 * index, [value]) : ordered(`2026-11-02T${10 + index}:00:00Z`, [value]))), more);
    return panelWords(answer, 0, drawing(answer, draw), words);
  };

  test('is its measure on All and the median with the peers it is over, or that there is none', () => {
    expect(said('qweek', panel('cost.sum', { median: 4, over: '2 values of Quota week' }), [4, 4])).toBe('All $10.00 · median $4.00 over 2 values of Quota week');
    expect(said('qweek', panel('cost.sum'), [null])).toBe('All $10.00 · no median');
    // The figures are the measure's own whether or not Relative reads the plot.
    expect(said('qweek', panel('cost.sum', { refused: 'no' }), [null], { all: { values: [null], n: [0], split: null, marks: null } })).toBe('All – · no median');
  });

  test('is which dots it draws: its items, or of its points the outliers alone', () => {
    const items = panel('cost.median.conversation', { kind: 'items', grain: 'conversation', dots: [item(0, 1), item(0, 2)], total_dots: 2 });
    const dots = (measure: Panel, draw: Partial<Draw>) => said('session_start', measure, [1, null, 3], { draw }).split(' · ').slice(2);
    expect(dots(items, {})).toEqual(['2 conversations as dots']);
    expect(dots({ ...items, dots: [item(0, 1)] }, {})).toEqual(['1 conversation as dots']);
    expect(dots(items, { dots: 'out' })).toEqual(['2 conversations, the outliers alone as dots']);
    expect(dots(items, { dots: 'none' })).toEqual(['2 conversations, no dots']);
    expect(dots(ratio('r:overhead'), {})).toEqual([]);
    expect(dots(ratio('r:overhead'), { dots: 'out' })).toEqual(['2 Pilot sessions, the outliers alone as dots']);
    expect(dots(panel('cost.sum'), { dots: 'out' })).toEqual([]);
    expect(dots(panel('cost.sum'), { dots: 'out', cols: false })).toEqual(['2 Pilot sessions, the outliers alone as dots']);
  });

  test('is what the band reads and from which item on it draws, with what it read before the first drawn', () => {
    const band = (more: Partial<Panel>, of: Parameters<typeof said>[3] = {}) => said('session_start', panel('cost.sum', more), Array(22).fill(1), { roll: { read: 10, before: 15 }, ...of }).split(' · ')[2];
    const from = (index: number) => Array.from({ length: 22 }, (_, each) => (each < index ? null : quartiles([1, 2, 3])));
    const rest = 'of the previous 10 Pilot sessions';
    expect(band({ band: from(15) })).toBe(`band: rolling median and IQR ${rest}, from the 16th on`);
    expect(band({ band: from(0), before: 15 })).toBe(`band: rolling median and IQR ${rest}, warmed up on 15 before the first drawn, from the first on`);
    expect([1, 2, 3, 10, 11, 12, 20, 21].map((index) => band({ band: from(index) })!.match(/the (\w+) on$/)![1])).toEqual(['2nd', '3rd', '4th', '11th', '12th', '13th', '21st', '22nd']);
    expect(band({ band: from(15) }, { draw: { med: false } })).toBe(`band: IQR ${rest}, from the 16th on`);
    expect(band({ band: from(15) }, { draw: { band: false } })).toBe(`rolling median ${rest}, from the 16th on`);
    expect(band({ band: from(15) }, { draw: { med: false, band: false } })).toBeUndefined();
    expect(band({ band: null })).toBeUndefined();
    // Before the catalogue has come.
    expect(band({ band: from(15) }, { words: { dimensions: undefined, measures: undefined } })).toBe('band: rolling median and IQR of the previous 10 points, from the 16th on');
  });

  test('is that the band is withheld, on how many, and from which item on it would draw', () => {
    const band = (before: number, more: Parameters<typeof said>[3] = {}) =>
      said('session_start', panel('cost.sum', { band: [null, null, null], before }), [1, null, 3], { roll: { read: 10, before: 15 }, ...more }).split(' · ')[2];
    expect(band(0)).toBe('band withheld: 2 Pilot sessions, drawn from the 16th on');
    expect(band(4)).toBe('band withheld: 2 Pilot sessions, warmed up on 4 before the first drawn, drawn from the 12th on');
    expect(band(0, { draw: { band: false } })).toBe('rolling median withheld: 2 Pilot sessions, drawn from the 16th on');
    expect(said('session_start', panel('cost.sum', { band: [null] }), [null])).toBe('All $10.00 · no median');
  });

  test('is under the chart, for each panel with more dots than those answered, how many there are', () => {
    const items = (total: number) => panel('cost.median.conversation', { kind: 'items', dots: [item(0, 1), item(0, 2)], total_dots: total });
    expect(dotsCut(series('qweek', [items(2), items(8250), panel('cost.sum')], [week(12, [1, 1, 1])]), ['One', 'Cost per conversation (median)', 'Cost'])).toEqual(['The latest 2 of 8,250 dots of Cost per conversation (median)']);
  });
});
