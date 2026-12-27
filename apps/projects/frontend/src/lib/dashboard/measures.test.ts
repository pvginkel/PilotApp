/**
 * The measures' rules on the page (F163.4, F163.6). + Measure's list: each fact's figures under its
 * label, then the ratios. A heading's panel: the aggregates a figure takes, the count on its fact's
 * counting figure alone, and the grains, its fact's own rows first, then each part its fact offers. A
 * measure added at the end, one shown moving there; removed, the last staying; moved; changed in
 * place. A custom ratio's format where no one picked one: a share where its two figures have one
 * format, else its numerator's; a ratio removed leaving a state that names it.
 */

import { describe, expect, test } from 'vitest';
import { added, aggregatesOf, changed, grainsOf, measureMenu, moved, namesRatio, overGrain, ratioFormat, removed, sideOf, withoutRatio } from '@/lib/dashboard/measures';
import type { Catalogue } from '@/lib/dashboard/queries';
import { measureKey, readState, writeState, type ViewState } from '@/lib/dashboard/state';
import { DIMENSIONS, MEASURES } from '@/testing/dashboard';

const keys = (state: ViewState) => state.measures.map(measureKey);

describe('+ Measure’s list', () => {
  test('holds each fact’s figures under its label, each at its own aggregate over its fact’s own rows, then the ratios', () => {
    const groups = measureMenu(MEASURES);
    expect(groups.map((group) => [group.heading, group.entries.map((entry) => `${entry.label} ${measureKey(entry.measure)}`)])).toEqual([
      ['Calls', ['Cost cost.sum', 'Calls calls.count']],
      ['Pilot turns', ['Pilot turns turns.count', 'Turn wall-clock turn_time.sum']],
      ['Ratios', ['Cost per call r:per_call']],
    ]);
  });
});

describe('A heading’s panel', () => {
  test('offers a figure every aggregate on its fact’s counting figure and every one but the count on another', () => {
    expect(aggregatesOf(MEASURES, 'cost').map((aggregate) => aggregate.key)).toEqual(['sum', 'median']);
    expect(aggregatesOf(MEASURES, 'calls').map((aggregate) => aggregate.key)).toEqual(['sum', 'median', 'count']);
  });

  test('offers its fact’s own rows first, then each part its fact offers, its own written as none', () => {
    expect(grainsOf(MEASURES, DIMENSIONS, 'cost').map((grain) => grain.key)).toEqual(['call', 'project', 'psession', 'pturn', 'conversation']);
    expect(grainsOf(MEASURES, DIMENSIONS, 'turns').map((grain) => grain.key)).toEqual(['pturn', 'project', 'psession']);
    const cost = readState('m=cost.median').measures[0] as Extract<ViewState['measures'][number], { kind: 'simple' }>;
    expect(measureKey(overGrain(MEASURES, cost, 'conversation'))).toBe('cost.median.conversation');
    expect(measureKey(overGrain(MEASURES, overGrain(MEASURES, cost, 'conversation'), 'call'))).toBe('cost.median');
  });
});

describe('The measures', () => {
  const state = readState('m=cost.sum&m=calls.count&m=turns.count');

  test('take one added at their end, one shown moving there', () => {
    expect(keys(added(state, { kind: 'ratio', key: 'per_call' }))).toEqual(['cost.sum', 'calls.count', 'turns.count', 'r:per_call']);
    expect(keys(added(state, state.measures[0]))).toEqual(['calls.count', 'turns.count', 'cost.sum']);
  });

  test('let one go, but for the last', () => {
    expect(keys(removed(state, 'calls.count'))).toEqual(['cost.sum', 'turns.count']);
    const one = readState('m=cost.sum');
    expect(removed(one, 'cost.sum')).toBe(one);
  });

  test('move one to a place counted before it is taken out, and change one in place', () => {
    expect(keys(moved(state, 2, 0))).toEqual(['turns.count', 'cost.sum', 'calls.count']);
    expect(keys(moved(state, 0, 3))).toEqual(['calls.count', 'turns.count', 'cost.sum']);
    expect(keys(moved(state, 0, 2))).toEqual(['calls.count', 'cost.sum', 'turns.count']);
    expect(keys(changed(state, 1, readState('m=calls.median').measures[0]))).toEqual(['cost.sum', 'calls.median', 'turns.count']);
  });
});

describe('A custom ratio', () => {
  const formatted: Catalogue = { ...MEASURES, figures: MEASURES.figures!.map((each) => ({ ...each, format: each.key === 'calls' || each.key === 'turns' ? 'count' : 'usd' })) };

  test('is written where no one picked a format as a share where its two figures have one format, else in its numerator’s', () => {
    expect(ratioFormat(formatted, sideOf('calls.count'), sideOf('turns.count'))).toBe('share');
    expect(ratioFormat(formatted, sideOf('cost.sum'), sideOf('turn_time.sum'))).toBe('share');
    expect(ratioFormat(formatted, sideOf('cost.sum'), sideOf('calls.count'))).toBe('usd');
    expect(ratioFormat(formatted, sideOf('calls.count'), sideOf('cost.median.conversation(source=chat)'))).toBe('count');
  });

  test('removed, leaves a state that names it: its column, its threshold on the By’s rows and a sort on it, the view with no measure left taking the one a state with none takes', () => {
    const state = readState('t=all&by=project&m=cost.sum&m=r:person_spend&c=@rows,gt,1,r:person_spend&c=~@rows,gt,2,r:per_call&o=desc,r%3Aperson_spend');
    expect(namesRatio(state, 'person_spend')).toBe(true);
    expect(namesRatio(state, 'person')).toBe(false);
    expect(writeState(withoutRatio(state, 'person_spend'))).toBe('t=all&by=project&m=cost.sum&c=~@rows,gt,2,r:per_call&col=none');

    const alone = readState('m=r:person_spend&c=@items,gt,1,cost.sum&o=desc,label');
    expect(writeState(withoutRatio(alone, 'person_spend'))).toBe('t=qw&by=project&m=cost.sum&c=@items,gt,1,cost.sum&col=none&o=desc,label');
    expect(namesRatio(readState('c=@rows,lt,2,r:person_spend'), 'person_spend')).toBe(true);
    expect(namesRatio(readState('m=r:person_spend:cost.sum/calls.count'), 'person_spend')).toBe(false);
  });
});
