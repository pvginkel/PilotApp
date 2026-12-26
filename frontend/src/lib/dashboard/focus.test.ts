/**
 * The focus (F164.7). Its ring stands at rest on what holds it and under the pointer on a value of a part
 * a view can be opened on, as the catalogue says; none on the row of none, nor on the focus itself in a
 * view where everything holds it. The view opened on a thing is the server's entry on it with the tab's
 * columns, its color, Relative and what its chart draws, and neither the values lit nor the presentation.
 */

import { describe, expect, test } from 'vitest';
import { openedOn, opensOn, refusesAll, ringOf } from '@/lib/dashboard/focus';
import type { Catalogue } from '@/lib/dashboard/queries';
import { focusNamed } from '@/lib/dashboard/scope';
import { entryOn, readState, writeState } from '@/lib/dashboard/state';
import { answerOf, dimension } from '@/testing/dashboard';
import { panel, type Panel } from '@/testing/dashboard-series';

type Dimension = NonNullable<Catalogue['dimensions']>[number];

const part = (key: string, focus: boolean, more: Partial<Dimension> = {}) => dimension(key, 'part', { focus, ...more });

describe('The ring', () => {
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

describe('A view opened on a thing', () => {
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
    const answer = (...measures: Partial<Panel>[]) => answerOf(measures.map((more) => panel('m', more)), []);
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
