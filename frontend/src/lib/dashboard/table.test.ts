/**
 * The table's text (F163.7): every row, the All row first, each measure's figure and its n, the
 * share, the color's split, the instant where the By's values have one, tab-separated or
 * comma-separated and quoted.
 */

import { describe, expect, test } from 'vitest';
import type { Rows } from '@/lib/dashboard/rows-layout';
import { tableText } from '@/lib/dashboard/table';
import { answered, answerOf, row } from '@/testing/dashboard';

/** The names of `answer()`'s measures, as the page builds them. */
const NAMES = ['Cost', 'Calls'];

/** Two projects' cost and Calls, the cost split by source. */
const answer = (over: Partial<Rows> = {}) =>
  answerOf(
    [answered('cost.sum', 'Cost'), answered('calls.count', 'Calls', { format: 'count', aggregate: 'count', stacks: false })],
    [row('p1', 'Recipes, "the box"', [1.5, 3], { n: [3, 3], split: [[1.5, 0], null] }), row('p2', null, [0.5, 1], { split: [[0, 0.5], null] })],
    {
      color: {
        key: 'source',
        label: 'Source',
        values: [
          { key: 'chat', label: 'Chat', total: 1.5, others: 0 },
          { key: 'pilot', label: null, total: 0.5, others: 0 },
        ],
      },
      all: { values: [2, 4], n: [4, 4], split: [[1.5, 0.5], null], marks: null },
      ...over,
    },
  );

describe('The table’s text', () => {
  test('holds every row, the All row first: each measure’s figure and its n, the share where the first measure sums, the first stacked measure split by the color', () => {
    expect(tableText(answer(), NAMES, '\t').split('\n')).toEqual([
      'Project\tCost\tn\tCalls\tn\tShare\tChat\tpilot',
      'All\t2\t4\t4\t4\t1\t1.5\t0.5',
      'Recipes, "the box"\t1.5\t3\t3\t3\t0.75\t1.5\t0',
      'p2\t0.5\t1\t1\t1\t0.25\t0\t0.5',
    ]);
  });

  test('quotes a cell with a comma or a quote in a CSV, and puts a tab or a line break in a cell as a space for the clipboard', () => {
    const rows = answer({ color: null, rows: [{ ...answer().rows[0], label: 'Tab\there\nand there' }, answer().rows[1]] });
    expect(tableText(answer({ color: null }), NAMES, ',').split('\n')[2]).toBe('"Recipes, ""the box""",1.5,3,3,3,0.75');
    expect(tableText(rows, NAMES, '\t').split('\n')[2]).toBe('Tab here and there\t1.5\t3\t3\t3\t0.75');
  });

  test('has no share where the first measure neither sums nor counts, and the instant after the label where the By’s values have one', () => {
    const median = answer().measures.map((measure, j) => (j === 0 ? { ...measure, aggregate: 'median', stacks: false } : measure));
    const rows = answer({ measures: median, color: null, rows: answer().rows.map((each, i) => ({ ...each, at: i === 0 ? '2026-11-07T08:52:00Z' : null })) });
    expect(tableText(rows, NAMES, ',').split('\n')).toEqual(['Project,At,Cost,n,Calls,n', 'All,,2,4,4,4', '"Recipes, ""the box""",2026-11-07T08:52:00Z,1.5,3,3,3', 'p2,,0.5,1,1,1']);
  });
});
