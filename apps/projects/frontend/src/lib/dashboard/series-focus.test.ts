/**
 * The focus in a series (F164.7): what holds it is ringed, its label naming it with its multiple of the
 * median, one for points whose labels would run into each other; and the pointer's panel names a point
 * and an item that hold it after its ring.
 */

import { stopClock } from 'pilot-ui/testing/clock';
import { beforeEach, describe, expect, test } from 'vitest';
import { focusLabels, type FocusMark } from '@/lib/dashboard/series-focus';
import { seriesTip, seriesUnder } from '@/lib/dashboard/series-pointer';
import { item, layOut, ordered, panel, ratio, series, WORDS } from '@/testing/dashboard-series';

// The fixtures' year: a time's words leave the year off only where it is the current one.
beforeEach(() => stopClock('2026-12-01T12:00:00Z'));

const measure = (text: string) => text.length * 5;

describe('In a series the focus’s label', () => {
  const ROOM = { left: 74, right: 1074, top: 30 };
  const labels = (marks: FocusMark[], { name = 'Spices', median = 2 as number | null, room = ROOM } = {}) => focusLabels(marks, { name, median }, room, measure);

  test('stands over its point at its right, naming it with its multiple of the median, and without one where there is no median', () => {
    expect(labels([{ x: 100, y: 200, value: 3 }])).toEqual([{ x: 112, y: 190, end: false, words: '◎ Spices, 1.5×' }]);
    expect(labels([{ x: 100, y: 200, value: 3 }], { median: null })[0].words).toBe('◎ Spices');
    // Never over the panel's top.
    expect(labels([{ x: 100, y: 32, value: 3 }])[0].y).toBe(40);
  });

  test('ends left of a point in the plot’s last quarter, and where its right lacks the room its left has', () => {
    const at = (x: number, room = ROOM) => labels([{ x, y: 200, value: 3 }], { room })[0];
    expect([at(825).x, at(825).end]).toEqual([813, true]);
    expect(at(824).end).toBe(false);
    const narrow = { left: 74, right: 274, top: 30 };
    expect([at(180, narrow).end, at(200, narrow).end]).toEqual([false, true]);
    expect(at(200, narrow).words).toBe('◎ Spices, 1.5×');
  });

  test('is one for neighbouring points whose labels would run into each other, over the highest, from the first’s right, with the least and the largest multiple', () => {
    expect(
      labels([
        { x: 100, y: 200, value: 2.4 },
        { x: 130, y: 185, value: 6.8 },
        { x: 160, y: 195, value: 3 },
      ]),
    ).toEqual([{ x: 112, y: 175, end: false, words: '◎ Spices, 1.2×–3.4×' }]);
    // One multiple said once.
    expect(
      labels([
        { x: 100, y: 200, value: 2.4 },
        { x: 130, y: 200, value: 2.4 },
      ])[0].words,
    ).toBe('◎ Spices, 1.2×');
    // Apart, one each: beside each other, and one far under the other.
    expect(
      labels([
        { x: 100, y: 200, value: 2 },
        { x: 400, y: 200, value: 2 },
      ]),
    ).toHaveLength(2);
    expect(
      labels([
        { x: 100, y: 200, value: 2 },
        { x: 110, y: 260, value: 1 },
      ]),
    ).toHaveLength(2);
  });

  test('joined grows over what it did not meet before, and joins that too', () => {
    // The third point's label meets the second's alone; the two together, wider by the multiples, run into the first's.
    const met = labels([
      { x: 194, y: 200, value: 2 },
      { x: 100, y: 200, value: 2 },
      { x: 110, y: 200, value: 9 },
    ]);
    expect(met).toEqual([{ x: 112, y: 190, end: false, words: '◎ Spices, 1.0×–4.5×' }]);
  });

  test('cuts a name too long for its room, its multiple kept', () => {
    const name = 'Sort every jar of the pantry by how often it is used';
    const [long] = labels([{ x: 100, y: 200, value: 3 }], { name });
    expect(long.words).toMatch(/^◎ Sort every jar.*…, 1\.5×$/);
    expect(measure(long.words)).toBeLessThanOrEqual(260);
    const [narrow] = labels([{ x: 200, y: 200, value: 3 }], { name, room: { left: 74, right: 302, top: 30 } });
    expect(narrow.x + measure(narrow.words)).toBeLessThanOrEqual(302);
    expect(narrow.words).toMatch(/…, 1\.5×$/);
  });
});

describe('A series', () => {
  const answer = series(
    'session_start',
    [panel('cost.sum', { median: 2 }), ratio('r:overhead'), panel('cost.median.pturn', { kind: 'items', median: 1, dots: [item(1, 3), item(1, 4, { focus: true, label: 'Turn 2' })], total_dots: 2 })],
    [ordered('2026-11-02T10:00:00Z', [2, 0.1, null], { marked: true, label: '#1' }), ordered('2026-11-03T10:00:00Z', [4, null, 3], { focus: true, marked: true, label: '#2' })],
  );
  const circles = (d: string | null) => (d === null ? 0 : d.split('M').length - 1);

  test('rings each point that holds the focus where it has a figure, and an item’s dot that does, and tells its name on the axis apart', () => {
    const { panels, names } = layOut(answer, { focus: '#2' });
    expect(panels.map(({ focusRings }) => circles(focusRings))).toEqual([1, 0, 1]);
    expect(panels.map((each) => each.focusLabels.map(({ words }) => words))).toEqual([['◎ #2, 2.0×'], [], ['◎ #2, 4.0×']]);
    expect(names.map(({ focus }) => focus)).toEqual([false, true]);
    // The ring round the column's top.
    const top = Number(/M[\d.]+,([\d.]+)a/.exec(panels[0].focusRings!)![1]);
    expect(top).toBeCloseTo(panels[0].scale[2].y, 1);
    // A series opened on nothing names none.
    expect(layOut(answer).panels.every((each) => each.focusLabels.length === 0)).toBe(true);
  });

  test('the pointer’s panel names a point and an item that hold the focus after its ring, in place of a mark’s sign', () => {
    const layout = layOut(answer, { focus: '#2' });
    const heads = (x: number, y: number) =>
      seriesTip(answer, seriesUnder(layout, 2, { x, y }), ['Cost', 'Overhead', 'Cost per turn'], WORDS, [], true).flatMap((line) => (line.kind === 'head' ? [line.words] : []));
    expect(heads(100, layout.top)).toEqual(['◇ #1']);
    const dot = layout.panels[2].places[1];
    expect(heads(dot.x, dot.y)).toEqual(['◎ #2', '◎ Turn 2 — 12 Nov 11:00']);
  });
});
