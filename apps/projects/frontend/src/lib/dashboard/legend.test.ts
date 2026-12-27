/** The legend of a series (F164.4), of the first measure that stacks, else of what the dots take their color by. */

import { describe, expect, test } from 'vitest';
import { legendOf } from '@/lib/dashboard/legend';
import { colored, panel, ratio, series, week } from '@/testing/dashboard-series';

describe('The legend of a series', () => {
  test('is of the first measure that stacks, each value its amount and its share of All', () => {
    const answer = series('qweek', [ratio('r:overhead'), panel('cost.sum', { stacks: true })], [week(12, [0.1, 3])], { color: colored(0, 2), all: { values: [0.1, 10], n: [1, 1], split: null, marks: null } });
    expect(legendOf(answer, ['Overhead ratio', 'Cost'])).toEqual({
      lead: 'Source, by Cost',
      values: [
        { value: 's0', fill: 'var(--series-0)', label: 'Source 0', amount: '$1.00 · 10%' },
        { value: '…', fill: 'var(--series-other)', label: '2 others', amount: '$2.00 · 20%' },
      ],
    });
  });

  test('where none stacks is of what its dots take their color by, each value’s share of the values’ whole', () => {
    const answer = series('qweek', [ratio('r:overhead')], [week(12, [0.1])], { color: colored(0, 0), colored_by: { key: 'cost.sum', label: 'Cost', format: 'usd' } });
    expect(legendOf(answer, ['Overhead ratio'])).toEqual({
      lead: 'Source: the dots by each point’s largest, by Cost',
      values: [
        { value: 's0', fill: 'var(--series-0)', label: 'Source 0', amount: '$1.00 · 33%' },
        { value: 's1', fill: 'var(--series-1)', label: 'Source 1', amount: '$2.00 · 67%' },
      ],
    });
  });

  test('says that nothing takes the color where nothing does, and is none with no color', () => {
    const answer = series('qweek', [ratio('r:overhead')], [week(12, [0.1])], { color: { ...colored(), label: 'Token kind' } });
    expect(legendOf(answer, ['Overhead ratio'])).toEqual({ lead: 'Color Token kind: no measure shown stacks.', values: [] });
    expect(legendOf(series('qweek', [panel('cost.sum')], []), ['Cost'])).toBeNull();
  });
});
