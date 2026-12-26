/**
 * The focus (F164.7), held with no page, the modules being pure. Its ring stands at rest on what holds it
 * and under the pointer on a value of a part a view can be opened on, as the catalogue says; none on the
 * row of none, nor on the focus itself in a view where everything holds it. The view opened on a thing is
 * the server's entry on it with the tab's columns, its color, Relative and what its chart draws, and
 * neither the values lit nor the presentation. In the rows the label gives way to the ring where that
 * shows, and a line stands under the rows that hold the focus. In a series what holds it is ringed, its
 * label naming it with its multiple of the median, one for points whose labels would run into each other;
 * and the pointer's panel names a point and an item that hold it after its ring. No browser, no backend.
 */

import { expect, test } from '@playwright/test';
import { openedOn, opensOn, refusesAll, ringOf, type Ring } from '@/lib/dashboard/focus';
import type { Answer, Catalogue } from '@/lib/dashboard/queries';
import { layOut as layOutRows, type Rows } from '@/lib/dashboard/rows-layout';
import { focusNamed } from '@/lib/dashboard/scope';
import { focusLabels, type FocusMark } from '@/lib/dashboard/series-focus';
import { seriesTip, seriesUnder } from '@/lib/dashboard/series-pointer';
import { entryOn, readState, writeState } from '@/lib/dashboard/state';
import { item, layOut, ordered, panel, point, ratio, series, WORDS } from '../support/dashboard-series';

type Dimension = NonNullable<Catalogue['dimensions']>[number];

const measure = (text: string) => text.length * 5;

const part = (key: string, focus: boolean, more: Partial<Dimension> = {}) => ({ key, label: key, group: 'part', focus, one: null, ...more }) as Dimension;

test.describe('The ring', () => {
  const project = part('project', true);
  const on = { dimension: 'project', key: 'p1' };

  test('stands at rest on a row that holds the focus, whatever the rows are by, and under the pointer on a value of a part with things', () => {
    expect(ringOf(project, { key: 'p1', holds: true }, on)).toBe('rest');
    expect(ringOf(part('model', false), { key: 'opus', holds: true }, on)).toBe('rest');
    expect(ringOf(project, { key: 'p2', holds: false }, on)).toBe('hover');
    expect(ringOf(project, { key: 'p2', holds: false }, null)).toBe('hover');
  });

  test('is on no value of another part, on no row of none, and not on the focus where everything holds it', () => {
    expect(ringOf(part('conversation', false), { key: 'c1', holds: false }, null)).toBeNull();
    expect(ringOf(undefined, { key: 'p1', holds: false }, null)).toBeNull();
    expect(ringOf(project, { key: null, holds: false }, null)).toBeNull();
    expect(ringOf(project, { key: 'p1', holds: false }, on)).toBeNull();
    expect(ringOf(project, { key: 'p1', holds: false }, { dimension: 'psession', key: 'p1' })).toBe('hover');
  });

  test('says what a press opens in the part’s noun, or its label where it has none', () => {
    expect(opensOn(part('psession', true, { label: 'Pilot session', one: 'Pilot session' }))).toBe('Focus on this Pilot session: open the view on it');
    expect(opensOn(part('errand', true, { label: 'Errand' }))).toBe('Focus on this Errand: open the view on it');
  });
});

test.describe('A view opened on a thing', () => {
  const entry = readState('t=wk,2026-11-12T10%3A00%3A00%2B00%3A00&by=pturn&m=cost.sum&m=misses.sum&dr=project:p1@project&dr=psession:s1@psession&col=none&f=psession:s1');

  test('keeps the tab’s columns, its color, Relative and what the chart draws, and takes the rest from the entry', () => {
    const was = readState(
      't=qw&by=psession&p=order&m=turns.count&m=r:overhead&dr=project:p1@project&c=source:chat&b=misses&col=model&o=asc,turns.count&d=items&sel=s1&f=project:p1&rel=1&mk=model&dw=dots:none,band:off&roll=5,5&lit=opus&ev=burnt&z=100,200',
    );
    expect(writeState(openedOn(entry, was))).toBe(
      't=wk,2026-11-12T10%3A00%3A00%2B00%3A00&by=pturn&m=turns.count&m=r:overhead&dr=project:p1@project&dr=psession:s1@psession&col=model&f=psession:s1&rel=1&mk=model&dw=dots:none,band:off&roll=5,5&ev=burnt',
    );
  });

  test('is asked of the server by the thing alone, its key as a state writes it', () => {
    expect(entryOn({ dimension: 'errand', key: 'a & b/1' })).toBe('f=errand:a%20%26%20b%2F1');
  });

  test('shows no figure where its By refuses every column with none standing in', () => {
    const refused = { refused: 'turns is a figure of Pilot turns, which have no errand' };
    const standIn = { key: 'part_cost.sum', label: 'Cost' };
    const answer = (...measures: Partial<ReturnType<typeof panel>>[]) => ({ measures: measures.map((more) => panel('m', more)) }) as unknown as Answer;
    expect(refusesAll(answer(refused, refused))).toBe(true);
    expect(refusesAll(answer(refused, {}))).toBe(false);
    expect(refusesAll(answer({ ...refused, stand_in: standIn }))).toBe(false);
  });

  test('has its focus named in a series alone, looked up in the view’s time', () => {
    const named = (state: string) => focusNamed(readState(state));
    expect(named('t=all&by=project&p=time,day&m=cost.sum&c=source:chat&col=none&f=psession:s1')).toEqual([{ dimension: 'psession', value: 's1', scope: 't=all&by=project&m=cost.sum&col=none' }]);
    expect(named('t=all&by=project&m=cost.sum&col=none&f=psession:s1')).toEqual([]);
    expect(named('t=all&by=project&p=time,day&m=cost.sum&col=none')).toEqual([]);
  });
});

test.describe('In the rows', () => {
  const LONG = 'Sort every jar of the pantry by how often it is used';
  const chart = (width: number, ...rows: [label: string, focus: boolean, ring: Ring | null][]) => {
    const answer = {
      by: { key: 'project', label: 'Project', group: 'part' },
      measures: [panel('cost.sum'), panel('calls.count')],
      color: null,
      all: { values: [9, 9], n: [9, 9], split: null, marks: null },
      rows: rows.map(([label, focus]) => ({ ...point(label, [3, 3], { focus }), label })),
      sort: { direction: 'desc', column: 'cost.sum' },
      total_rows: rows.length,
      zone: 'Europe/Amsterdam',
    } as unknown as Rows;
    return layOutRows(answer, { width, relative: false, all: false, measure, names: ['Cost', 'Calls'], ringOf: ({ key }) => rows.find(([label]) => label === key)![2] });
  };

  test('a label is cut short of the ring where it stands at rest, and while it shows under the pointer; one with no ring has its column, and under the pointer is cut short of the items’ sign', () => {
    // The label's column is 220 px, the ring 30 before its end and the items' sign 14.
    const layout = chart(1000, [LONG, true, 'rest'], [`${LONG}.`, false, 'hover'], [`${LONG}!`, false, null], ['Bikes', false, 'hover']);
    expect([layout.ringX, layout.itemsX]).toEqual([190, 206]);
    const [rest, hover, none, short] = layout.rows;
    const end = (label: string) => 6 + measure(label);
    expect(end(rest.label)).toBeLessThanOrEqual(186);
    expect(end(rest.label)).toBeGreaterThan(175);
    expect(rest.hover).toBe(rest.label);
    expect(end(hover.label)).toBeGreaterThan(190);
    expect(end(hover.hover)).toBeLessThanOrEqual(186);
    expect(hover.hover).toMatch(/…$/);
    expect(end(none.label)).toBeGreaterThan(202);
    expect(end(none.hover)).toBeLessThanOrEqual(202);
    expect(end(none.hover)).toBeGreaterThan(190);
    expect([short.label, short.hover]).toEqual(['Bikes', 'Bikes']);
    expect(layout.rows.map(({ whole }) => whole)).toEqual([LONG, `${LONG}.`, `${LONG}!`, 'Bikes']);
  });

  test('a line stands under the last row that holds the focus, and none where none does', () => {
    const layout = chart(1000, ['Pantry', true, 'rest'], ['Rides', true, 'rest'], ['Bikes', false, 'hover']);
    expect(layout.rows.map(({ focus }) => focus)).toEqual([true, true, false]);
    expect(layout.focusEnd).toBe(layout.rows[2].y - 1);
    expect(chart(1000, ['Bikes', false, 'hover']).focusEnd).toBeNull();
  });
});

test.describe('In a series the focus’s label', () => {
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

test.describe('A series', () => {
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
