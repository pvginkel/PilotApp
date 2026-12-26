/**
 * A By's sort kept within a tab (F161.6): a sort picked remembered for the By, a move landing on a
 * By taking the one remembered for it, the first being the state the tab opened with; one on a
 * measure hidden forgotten, the opened one's among them; a measure changed in place taking the
 * sorts on it along. A heading's press sorts by its column, the largest first, then the other way.
 */

import { describe, expect, test } from 'vitest';
import { byPicked } from '@/lib/dashboard/head';
import { added, changed, removed } from '@/lib/dashboard/measures';
import { drilled, upTo } from '@/lib/dashboard/scope';
import { settle, sortedBy, type Sorts } from '@/lib/dashboard/sorts';
import { readState, writeState } from '@/lib/dashboard/state';
import { DIMENSIONS } from '@/testing/dashboard';

describe('A By’s sort within a tab', () => {
  const link = readState('t=all&by=project&m=cost.sum&m=calls.count&col=none&o=asc,calls.count');
  const memory = (sorts: Sorts = {}) => ({ sorts, opened: link });

  test('is its opened state’s first, put back by a step back up the drill path; a sort picked is remembered for the By the view asks', () => {
    const down = drilled(link, 'p1', 'psession', DIMENSIONS)!;
    const there = settle(memory(), link, down, DIMENSIONS);
    expect(there.state.by).toBe('psession');
    expect(there.state.sort).toBeNull();
    expect(there.sorts).toEqual({});

    const picked = settle(memory(there.sorts), there.state, { ...there.state, sort: sortedBy({ direction: 'desc', column: 'cost.sum' }, 'cost.sum') }, DIMENSIONS);
    expect(picked.state.sort).toEqual({ direction: 'asc', column: 'cost.sum' });
    expect(picked.sorts).toEqual({ psession: { direction: 'asc', column: 'cost.sum' } });

    const back = settle(memory(picked.sorts), picked.state, upTo(picked.state, -1, DIMENSIONS), DIMENSIONS);
    expect(back.state.by).toBe('project');
    expect(back.state.sort).toEqual({ direction: 'asc', column: 'calls.count' });

    const again = settle(memory(back.sorts), back.state, drilled(back.state, 'p1', 'psession', DIMENSIONS)!, DIMENSIONS);
    expect(again.state.sort).toEqual({ direction: 'asc', column: 'cost.sum' });
  });

  test('is put back where its By is picked again, a By picked with none remembered having none', () => {
    const kept: Sorts = { psession: { direction: 'asc', column: 'cost.sum' } };
    const turns = settle(memory(kept), link, byPicked(link, 'pturn', DIMENSIONS), DIMENSIONS);
    expect(turns.state.by).toBe('pturn');
    expect(turns.state.sort).toBeNull();

    const back = settle(memory(turns.sorts), turns.state, byPicked(turns.state, 'project', DIMENSIONS), DIMENSIONS);
    expect(back.state.by).toBe('project');
    expect(back.state.sort).toEqual({ direction: 'asc', column: 'calls.count' });
    expect(back.sorts).toEqual(kept);
  });

  test('keeps the time and the chips’ moves to themselves: the sort stands as the state has it', () => {
    const one = readState('t=all&by=project&m=cost.sum&col=none');
    const moved = settle({ sorts: { project: { direction: 'asc', column: 'cost.sum' } }, opened: null }, one, { ...one, time: { kind: 'preset', key: 'qw' } }, DIMENSIONS);
    expect(moved.state.sort).toBeNull();
  });

  test('forgets a sort on a measure hidden, the one the tab opened with among them, and the view’s', () => {
    const sorted = readState(writeState({ ...link, sort: { direction: 'desc', column: 'calls.count' } }));
    const hidden = settle(memory({ psession: { direction: 'desc', column: 'calls.count' } }), sorted, removed(sorted, 'calls.count'), DIMENSIONS);
    expect(hidden.state.sort).toBeNull();
    expect(hidden.sorts).toEqual({ project: null, psession: null });

    const shown = added(hidden.state, readState('m=calls.count').measures[0]);
    const down = settle(memory(hidden.sorts), shown, drilled(shown, 'p1', 'psession', DIMENSIONS)!, DIMENSIONS);
    const up = settle(memory(down.sorts), down.state, upTo(down.state, -1, DIMENSIONS), DIMENSIONS);
    expect(up.state.sort).toBeNull();
  });

  test('takes the sorts on a measure changed in place, its aggregate or its grain, along with it', () => {
    const median = readState('m=calls.median').measures[0];
    const next = settle(memory({ psession: { direction: 'desc', column: 'cost.sum' } }), link, changed(link, 1, median), DIMENSIONS);
    expect(next.state.sort).toEqual({ direction: 'asc', column: 'calls.median' });
    expect(next.sorts).toEqual({ project: { direction: 'asc', column: 'calls.median' }, psession: { direction: 'desc', column: 'cost.sum' } });
  });
});

describe('A heading’s press', () => {
  test('sorts by its column the largest first, then the other way', () => {
    expect(sortedBy({ direction: 'desc', column: 'cost.sum' }, 'calls.count')).toEqual({ direction: 'desc', column: 'calls.count' });
    expect(sortedBy({ direction: 'desc', column: 'calls.count' }, 'calls.count')).toEqual({ direction: 'asc', column: 'calls.count' });
    expect(sortedBy({ direction: 'asc', column: 'calls.count' }, 'calls.count')).toEqual({ direction: 'desc', column: 'calls.count' });
  });
});
