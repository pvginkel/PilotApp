/**
 * The focus in the rows (F164.7): a label gives way to the ring where that shows, and a line stands under
 * the rows that hold the focus.
 */

import { describe, expect, test } from 'vitest';
import type { Ring } from '@/lib/dashboard/focus';
import { layOut } from '@/lib/dashboard/rows-layout';
import { answerOf, row } from '@/testing/dashboard';
import { panel } from '@/testing/dashboard-series';

const measure = (text: string) => text.length * 5;

describe('In the rows', () => {
  const LONG = 'Sort every jar of the pantry by how often it is used';
  const chart = (width: number, ...rows: [label: string, focus: boolean, ring: Ring | null][]) => {
    const answer = answerOf(
      [panel('cost.sum'), panel('calls.count')],
      rows.map(([label, focus]) => row(label, label, [3, 3], { focus })),
      { all: { values: [9, 9], n: [9, 9], split: null, marks: null } },
    );
    return layOut(answer, { width, relative: false, all: false, measure, names: ['Cost', 'Calls'], ringOf: ({ key }) => rows.find(([label]) => label === key)![2] });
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
