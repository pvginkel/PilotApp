/**
 * The card's head's rules on the page (F163.2, F163.3). By's list: the parts and the attributes in
 * the catalogue's order, each its count once it has come, those with one value or none hidden behind
 * "n hidden" and shown muted where the list is unfolded or searched, the By at hand and a favorite
 * never hidden, the favorites rising to Favorites in the list's own order. The presentation's control:
 * in order offered where the By has an order, over time by the catalogue's grains under their short
 * names. Color's: By's with no
 * counts and none hidden, None and Token kind under a rule after it, None taking no star. A By picked
 * lets go of the sort and the drawer's row, its item and its call, a series in order or lanes the By
 * cannot have falling back to rows; a presentation picked keeps the sort between rows and a table and
 * lets it go into and out of a series, over time by the first grain, as a grain picked does, each
 * letting go of the drawer's row, its item and its call; a color picked lets go of its values lit.
 */

import { describe, expect, test } from 'vitest';
import { byList, byPicked, colored, colorList, grained, grainsOverTime, presentations, presented, type Group } from '@/lib/dashboard/head';
import type { Catalogue } from '@/lib/dashboard/queries';
import { readState, writeState } from '@/lib/dashboard/state';
import { dimension } from '@/testing/dashboard';

const DIMENSIONS: Catalogue = {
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
};

/** Each group's heading and its entries' labels, a muted one's marked `(muted)`, a starred one's `*`. */
const shape = (groups: Group[]) =>
  groups.map((group) => [group.heading, group.entries.map((entry) => `${entry.label}${entry.starred ? '*' : ''}${entry.muted ? ' (muted)' : ''}`)]);

const COUNTS = new Map([
  ['project', 1],
  ['psession', 3],
  ['call', 0],
  ['source', 2],
  ['model', 1],
  ['rewind', 1],
]);

describe('By’s list', () => {
  test('holds the parts and the attributes in the catalogue’s order, no time or order dimension, each its count once it has come', () => {
    const { groups, hidden } = byList(DIMENSIONS, { by: 'project', favourites: [], counts: new Map(), search: '', unfolded: false });
    expect(shape(groups)).toEqual([
      ['Parts', ['Project', 'Pilot session', 'Pilot turn', 'Call']],
      ['Attributes', ['Source', 'Model', 'Rewind', 'Turn cause']],
    ]);
    expect(groups.flatMap((group) => group.entries.map((entry) => entry.count))).toEqual(Array(8).fill(null));
    expect(groups[0].entries[0].on).toBe(true);
    expect(groups[0].entries[0].line).toBe("project's line");
    expect(hidden).toBe(0);
  });

  test('hides those with one value or none behind "n hidden", the By at hand and a favorite never; unfolded or searched it shows them muted', () => {
    const folded = byList(DIMENSIONS, { by: 'project', favourites: ['model'], counts: COUNTS, search: '', unfolded: false });
    expect(shape(folded.groups)).toEqual([
      ['Favorites', ['Model*']],
      ['Parts', ['Project', 'Pilot session', 'Pilot turn']],
      ['Attributes', ['Source', 'Turn cause']],
    ]);
    expect(folded.hidden).toBe(2);
    expect(folded.groups[1].entries.map((entry) => entry.count)).toEqual([1, 3, null]);

    const unfolded = byList(DIMENSIONS, { by: 'project', favourites: ['model'], counts: COUNTS, search: '', unfolded: true });
    expect(shape(unfolded.groups)).toEqual([
      ['Favorites', ['Model*']],
      ['Parts', ['Project', 'Pilot session', 'Pilot turn', 'Call (muted)']],
      ['Attributes', ['Source', 'Rewind (muted)', 'Turn cause']],
    ]);
    expect(unfolded.hidden).toBe(0);

    const searched = byList(DIMENSIONS, { by: 'project', favourites: [], counts: COUNTS, search: ' RE ', unfolded: false });
    expect(shape(searched.groups)).toEqual([['Attributes', ['Rewind (muted)']]]);
    expect(searched.hidden).toBe(0);
    expect(byList(DIMENSIONS, { by: 'project', favourites: [], counts: COUNTS, search: 'nothing', unfolded: false }).groups).toEqual([]);
  });

  test('lifts its favorites to Favorites at the top in the list’s own order, whatever the order starred', () => {
    const { groups } = byList(DIMENSIONS, { by: 'source', favourites: ['turn_cause', 'call', 'project'], counts: new Map(), search: '', unfolded: false });
    expect(shape(groups)).toEqual([
      ['Favorites', ['Project*', 'Call*', 'Turn cause*']],
      ['Parts', ['Pilot session', 'Pilot turn']],
      ['Attributes', ['Source', 'Model', 'Rewind']],
    ]);
  });
});

describe('Color’s list', () => {
  test('is By’s with no counts and none hidden, None and Token kind under a rule after it, None alone taking no star', () => {
    const groups = colorList(DIMENSIONS, { color: null, favourites: [], search: '' });
    expect(shape(groups)).toEqual([
      ['Parts', ['Project', 'Pilot session', 'Pilot turn', 'Call']],
      ['Attributes', ['Source', 'Model', 'Rewind', 'Turn cause']],
      [null, ['None', 'Token kind']],
    ]);
    const [none, tokenKind] = groups[2].entries;
    expect([none.key, none.on, none.stars]).toEqual([null, true, false]);
    expect([tokenKind.key, tokenKind.stars]).toEqual(['token_kind', true]);
    expect(groups.flatMap((group) => group.entries.map((entry) => entry.count))).toEqual(Array(10).fill(null));
  });

  test('lifts its favorites, Token kind among them, to Favorites in the list’s own order; a search finds None and Token kind too', () => {
    expect(shape(colorList(DIMENSIONS, { color: 'model', favourites: ['token_kind', 'model'], search: '' }))).toEqual([
      ['Favorites', ['Model*', 'Token kind*']],
      ['Parts', ['Project', 'Pilot session', 'Pilot turn', 'Call']],
      ['Attributes', ['Source', 'Rewind', 'Turn cause']],
      [null, ['None']],
    ]);
    expect(shape(colorList(DIMENSIONS, { color: null, favourites: [], search: 'n' }))).toEqual([
      ['Parts', ['Pilot session', 'Pilot turn']],
      ['Attributes', ['Rewind', 'Turn cause']],
      [null, ['None', 'Token kind']],
    ]);
  });
});

const written = (state: string) => readState(state);

describe('The presentation’s control', () => {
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

describe('A pick in the head', () => {
  test('of a By lets go of the sort and the drawer’s row, its item and its call, keeping rows, a table and a series over time', () => {
    expect(writeState(byPicked(written('t=qw&by=project&m=cost.sum&col=none&o=asc,cost.sum&d=items&sel=p1&ig=conversation&it=conversation,c1&call=7'), 'model', DIMENSIONS))).toBe(
      't=qw&by=model&m=cost.sum&col=none&d=items',
    );
    expect(writeState(byPicked(written('t=qw&by=project&p=table&m=cost.sum&col=none'), 'model', DIMENSIONS))).toBe('t=qw&by=model&p=table&m=cost.sum&col=none');
    expect(writeState(byPicked(written('t=l8&by=project&p=time,qweek&m=cost.sum&col=none'), 'source', DIMENSIONS))).toBe('t=l8&by=source&p=time,qweek&m=cost.sum&col=none');
  });

  test('of a By falls back to rows from a series in order where it has no order dimension, and from lanes where it is no part', () => {
    expect(writeState(byPicked(written('t=qw&by=psession&p=order&m=cost.sum&col=none'), 'model', DIMENSIONS))).toBe('t=qw&by=model&m=cost.sum&col=none');
    expect(writeState(byPicked(written('t=qw&by=project&p=lanes&m=cost.sum&col=none'), 'source', DIMENSIONS))).toBe('t=qw&by=source&m=cost.sum&col=none');
    expect(writeState(byPicked(written('t=qw&by=project&p=lanes&m=cost.sum&col=none'), 'psession', DIMENSIONS))).toBe('t=qw&by=psession&p=lanes&m=cost.sum&col=none');
  });

  const show = (state: string, presentation: Parameters<typeof presented>[1]) => writeState(presented(written(state), presentation, DIMENSIONS));

  test('of rows or a table keeps the sort, and lets go of the drawer’s row, its item and its call', () => {
    expect(show('t=qw&by=project&m=cost.sum&col=none&o=asc,cost.sum&sel=p1&it=conversation,c1&call=7', 'table')).toBe('t=qw&by=project&p=table&m=cost.sum&col=none&o=asc,cost.sum');
    expect(show('t=qw&by=project&p=table&m=cost.sum&col=none&o=desc,n', 'rows')).toBe('t=qw&by=project&m=cost.sum&col=none&o=desc,n');
  });

  test('of a series lets the sort go, as one left does, over time by the first grain; a grain picked keeps the presentation', () => {
    expect(show('t=l8&by=project&m=cost.sum&col=none&o=asc,cost.sum&sel=p1&it=conversation,c1&call=7', 'time')).toBe('t=l8&by=project&p=time,qweek&m=cost.sum&col=none');
    expect(show('t=l8&by=psession&p=time,hod&m=cost.sum&col=none', 'order')).toBe('t=l8&by=psession&p=order&m=cost.sum&col=none');
    expect(show('t=l8&by=project&p=time,qweek&m=cost.sum&col=none&o=desc,cost.sum', 'rows')).toBe('t=l8&by=project&m=cost.sum&col=none');
    expect(writeState(grained(written('t=l8&by=project&p=time,qweek&m=cost.sum&col=none&o=asc,axis&sel=p1&it=conversation,c1&call=7'), 'hod'))).toBe('t=l8&by=project&p=time,hod&m=cost.sum&col=none');
  });

  test('of a color lets go of the color’s values lit', () => {
    expect(writeState(colored(written('t=qw&by=project&m=cost.sum&col=source&lit=chat'), 'model'))).toBe('t=qw&by=project&m=cost.sum&col=model');
    expect(writeState(colored(written('t=qw&by=project&m=cost.sum&col=source'), null))).toBe('t=qw&by=project&m=cost.sum&col=none');
  });
});
