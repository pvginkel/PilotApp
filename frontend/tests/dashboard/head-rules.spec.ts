/**
 * The presentation's control's rules on the page (F163.3), held with no page, the module being pure:
 * in order offered where the By has an order, over time by the catalogue's grains under their short
 * names. The head's other rules, By's list, Color's and what a pick lets go of, are
 * src/lib/dashboard/head.test.ts's. No browser, no backend.
 */

import { expect, test } from '@playwright/test';
import { grainsOverTime, presentations } from '@/lib/dashboard/head';
import type { Catalogue } from '@/lib/dashboard/queries';
import { readState } from '@/lib/dashboard/state';

type Dimension = NonNullable<Catalogue['dimensions']>[number];

/** A dimension of the catalogue's, as much of it as the rules read. */
function dimension(key: string, group: Dimension['group'], more: Partial<Dimension> = {}): Dimension {
  return { key, label: key, group, line: `${key}'s line`, null: `(No ${key})`, facts: ['call'], values: null, one: null, many: null, next: null, next_null: null, next_held: null, base: null, focus: false, unit: null, ...more };
}

const DIMENSIONS = {
  part: 'dimensions',
  dimensions: [
    dimension('project', 'part', { label: 'Project' }),
    dimension('psession', 'part', { label: 'Pilot session', many: 'Pilot sessions' }),
    dimension('pturn', 'part', { label: 'Pilot turn' }),
    dimension('call', 'part', { label: 'Call' }),
    dimension('source', 'attribute', { label: 'Source' }),
    dimension('model', 'attribute', { label: 'Model' }),
    dimension('rewind', 'attribute', { label: 'Rewind' }),
    dimension('turn_cause', 'attribute', { label: 'Turn cause' }),
    dimension('qweek', 'time', { label: 'Quota week' }),
    dimension('hod', 'time', { label: 'Hour of day' }),
    dimension('sitting_part', 'time', { label: 'Part of a sitting' }),
    dimension('session_start', 'order', { label: 'Pilot session, in the order created', base: 'psession' }),
  ],
} as Catalogue;

const written = (state: string) => readState(state);

test.describe('The presentation’s control', () => {
  const offers = (state: string) => presentations(written(state), DIMENSIONS).map((choice) => choice.label);

  test('offers rows, in order where the By has an order, over time and a table, over time once the catalogue has come', () => {
    expect(offers('by=psession')).toEqual(['Rows', 'In order', 'Over time', 'Table']);
    expect(offers('by=project')).toEqual(['Rows', 'Over time', 'Table']);
    expect(offers('by=source&p=lanes')).toEqual(['Rows', 'Over time', 'Table']);
    expect(presentations(written('by=psession'), undefined).map((choice) => choice.label)).toEqual(['Rows', 'Table']);
    expect(presentations(written('by=psession'), DIMENSIONS)[1].title).toBe('The Pilot sessions as points in order, with the rolling median and its band');
  });

  test('has over time the catalogue’s time dimensions, in its order, by their short names, one with none by its own', () => {
    expect(grainsOverTime(DIMENSIONS).map(({ value, label, title }) => [value, label, title])).toEqual([
      ['qweek', 'Week', "qweek's line"],
      ['hod', 'Hour', "hod's line"],
      ['sitting_part', 'Part of a sitting', "sitting_part's line"],
    ]);
  });
});
