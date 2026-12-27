/**
 * The scope's rules on the page (F162.3, F162.4), held with no page, the module being pure: a row
 * drills into its value, the By moving to what the answer says it opens; a part's row pushes a level,
 * a level of a dimension the stack holds replacing it and those under it, each level keeping what was
 * asked as it was drilled into; an attribute's row keeps its value in a chip, in place of a plain one
 * on it; a drill from a series lands on rows; a row that opens nothing, a Call's, drills into nothing;
 * an item's dot in a series pushes its own part's level; a point over time sets the time to itself and
 * steps the grain down, a weekday's or an hour's kept in a chip on rows; a step back up puts back the
 * By and the presentation the next level was drilled from, that level's own part where it does not say
 * its By, and over time the part the levels left open; a drill and a step let go of the sort, the
 * drawer's row, its item and its call, a chip removed of all but the sort. A level is named by a lookup in
 * the view's time and the levels down to it, a chip's value in the view's time alone. What is drawn leads on
 * only from the view it is of. In the path a
 * level says only what no level before it said; a chip's values are cut past three, before "n more". A
 * quick filter's name is filled with its chip's words, cut to the 60 characters the server takes.
 */

import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, test } from 'vitest';
import type { Catalogue } from '@/lib/dashboard/queries';
import { chipText, chipWords, drilled, intoItem, leadsFrom, pathWords, QUICK_FILTER_NAME_LENGTH, quickFilterName, timed, unchipped, upTo, valuesNamed } from '@/lib/dashboard/scope';
import { readState, writeState, type Chip } from '@/lib/dashboard/state';
import { dimension } from '@/testing/dashboard';

const DIMENSIONS: Catalogue = {
  part: 'dimensions',
  dimensions: [
    dimension('project', 'part', { label: 'Project', next: 'psession', next_null: 'sitting' }),
    dimension('psession', 'part', { label: 'Pilot session', next: 'pturn' }),
    dimension('pturn', 'part'),
    dimension('conversation', 'part'),
    dimension('call', 'part'),
    dimension('source', 'attribute', { label: 'Source' }),
    dimension('qweek', 'time', { next: 'day', unit: 'quota_week' }),
    dimension('day', 'time', { next: 'hod', unit: 'day' }),
    dimension('weekday', 'time'),
    dimension('hod', 'time'),
    dimension('session_start', 'order', { base: 'psession' }),
    dimension('turn_seq', 'order', { base: 'pturn' }),
  ],
};

const view = (written: string) => readState(written);

/** The state `written` drilled into the row of `value`, which the answer says opens `next`. */
const drill = (written: string, value: string | null, next: string | null) => {
  const led = drilled(view(written), value, next, DIMENSIONS);
  return led === null ? null : writeState(led);
};

describe('A drill', () => {
  test('into a part’s row pushes its level, drilled from the By, and moves the By to what the row opens, letting go of the sort, the drawer’s row, its item and its call', () => {
    const projects = 't=qw&by=project&m=cost.sum&col=none&o=asc,cost.sum&d=items&sel=p1&ig=conversation&it=conversation,c1&call=7';
    expect(drill(projects, 'p1', 'psession')).toBe('t=qw&by=psession&m=cost.sum&dr=project:p1@project&col=none&d=items');
    expect(drill(projects, 'p2', 'errand')).toBe('t=qw&by=errand&m=cost.sum&dr=project:p2@project&col=none&d=items');
    expect(drill('t=qw&by=psession&m=cost.sum&dr=project:p1@project&col=none', 's1', 'pturn')).toBe(
      't=qw&by=pturn&m=cost.sum&dr=project:p1@project&dr=psession:s1@psession&col=none',
    );
  });

  test('into the row with none pushes the level with none', () => {
    expect(drill('t=qw&by=project&m=cost.sum&col=none', null, 'sitting')).toBe('t=qw&by=sitting&m=cost.sum&dr=project:~@project&col=none');
  });

  test('into a dimension the stack holds already replaces its level and those under it', () => {
    expect(drill('t=qw&by=project&m=cost.sum&dr=project:p1@project&dr=psession:s1@psession&col=none', 'p2', 'psession')).toBe(
      't=qw&by=psession&m=cost.sum&dr=project:p2@project&col=none',
    );
  });

  test('from a series lands on rows, the level keeping the series’ grain or order', () => {
    expect(drill('t=l8&by=project&p=time,qweek&m=cost.sum&col=source', 'p1', 'psession')).toBe('t=l8&by=psession&m=cost.sum&dr=project:p1@qweek&col=source');
    expect(drill('t=qw&by=psession&p=order&m=cost.sum&col=none', 's1', 'pturn')).toBe('t=qw&by=pturn&m=cost.sum&dr=psession:s1@session_start&col=none');
  });

  test('into an attribute’s row keeps its value in a chip, in place of a plain one on it, the By what the row opens', () => {
    expect(drill('t=qw&by=source&m=cost.sum&dr=project:p1@project&c=source:work&c=~source:pilot&col=none', 'chat', 'errand')).toBe(
      't=qw&by=errand&m=cost.sum&dr=project:p1@project&c=~source:pilot&c=source:chat&col=none',
    );
  });

  test('into a row that opens nothing, a Call’s, is none: it opens in the items’ drawer', () => {
    expect(drill('t=qw&by=call&m=cost.sum&col=none', 'c1', null)).toBeNull();
  });

  test('into an item’s dot pushes a level of the item’s part, whatever the By, on rows; into a Call’s none', () => {
    const into = (written: string, part: string, value: string, next: string | null) => {
      const led = intoItem(view(written), part, value, next, DIMENSIONS);
      return led === null ? null : writeState(led);
    };
    const over = 't=all&by=project&p=time,day&m=cost.median.pturn&dr=project:p1@project&col=none&sel=~';
    expect(into(over, 'pturn', '36', 'conversation')).toBe('t=all&by=conversation&m=cost.median.pturn&dr=project:p1@project&dr=pturn:36@day&col=none');
    expect(into('t=all&by=psession&p=order&m=cost.median.pturn&col=none', 'pturn', '36', 'conversation')).toBe(
      't=all&by=conversation&m=cost.median.pturn&dr=pturn:36@session_start&col=none',
    );
    expect(into(over, 'call', '7', null)).toBeNull();
  });
});

describe('A click on a point over time', () => {
  const click = (written: string, value: string) => {
    const led = timed(view(written), value, DIMENSIONS);
    return led === null ? null : writeState(led);
  };
  const rest = 'm=cost.sum&dr=project:p1@project&c=source:work&col=none';

  test('sets the time to a quota week or a day and steps the grain down, the By, the drill and the chips kept', () => {
    expect(click(`t=l8&by=source&p=time,qweek&${rest}&sel=~&ig=pturn&it=pturn,1&call=7`, '2026-11-12T10:00:00Z')).toBe(`t=wk,2026-11-12T10%3A00%3A00Z&by=source&p=time,day&${rest}`);
    expect(click(`t=l8&by=source&p=time,day&${rest}`, '2026-11-12')).toBe(`t=c,2026-11-12,2026-11-12&by=source&p=time,hod&${rest}`);
  });

  test('keeps a weekday or an hour in a chip, in place of a plain one on it, on rows', () => {
    expect(click('t=l8&by=project&p=time,weekday&m=cost.sum&c=weekday:1&c=~weekday:2&col=none', '4')).toBe('t=l8&by=project&m=cost.sum&c=~weekday:2&c=weekday:4&col=none');
    expect(click('t=l8&by=project&p=time,hod&m=cost.sum&col=none', '9')).toBe('t=l8&by=project&m=cost.sum&c=hod:9&col=none');
  });

  test('is none before the catalogue’s dimensions have come', () => {
    expect(timed(view('t=l8&by=project&p=time,day&m=cost.sum&col=none'), '2026-11-12', undefined)).toBeNull();
  });
});

test('A series leads on from the view at hand, and not from the view at another grain, whose own is on its way', () => {
  const rest = 'm=calls.count&c=project:p1&col=none';
  const drawn = `#dash/t=all&by=project&p=time,qweek&${rest}`;
  expect(leadsFrom(drawn, view(`t=all&by=project&p=time,qweek&${rest}`))).toBe(true);
  expect(leadsFrom(drawn, view(`t=all&by=project&p=time,hod&${rest}`))).toBe(false);
});

describe('A step back up the drill path', () => {
  const deep = 't=qw&by=pturn&m=cost.sum&dr=project:p1@project&dr=psession:s1@psession&col=none&o=asc,cost.sum&sel=~&ig=conversation&it=conversation,c1&call=7';
  const up = (written: string, index: number) => writeState(upTo(view(written), index, DIMENSIONS));

  test('to a level drops those under it and puts back the By the next was drilled from; to All clears the drill', () => {
    expect(up(deep, 0)).toBe('t=qw&by=psession&m=cost.sum&dr=project:p1@project&col=none');
    expect(up(deep, -1)).toBe('t=qw&by=project&m=cost.sum&col=none');
  });

  test('to a level drilled from a series puts the series back', () => {
    expect(up('t=l8&by=psession&m=cost.sum&dr=project:p1@qweek&col=source', -1)).toBe('t=l8&by=project&p=time,qweek&m=cost.sum&col=source');
    expect(up('t=qw&by=pturn&m=cost.sum&dr=psession:s1@session_start&col=none', -1)).toBe('t=qw&by=psession&p=order&m=cost.sum&col=none');
    expect(up('t=qw&by=conversation&m=cost.sum&dr=pturn:t1@turn_seq&col=none', -1)).toBe('t=qw&by=pturn&p=order&m=cost.sum&col=none');
  });

  test('to a series over time, from an item of any part, is By what the levels left open', () => {
    const turn = 't=l8&by=conversation&m=cost.sum';
    expect(up(`${turn}&dr=pturn:36@day&col=none`, -1)).toBe('t=l8&by=project&p=time,day&m=cost.sum&col=none');
    expect(up(`${turn}&dr=project:p1@project&dr=pturn:36@day&col=none`, 0)).toBe('t=l8&by=psession&p=time,day&m=cost.sum&dr=project:p1@project&col=none');
    expect(up(`${turn}&dr=project:~@project&dr=pturn:36@day&col=none`, 0)).toBe('t=l8&by=sitting&p=time,day&m=cost.sum&dr=project:~@project&col=none');
    // A part that opens nothing the catalogue says is its own.
    expect(up(`${turn}&dr=conversation:c1@conversation&dr=pturn:36@day&col=none`, 0)).toBe('t=l8&by=conversation&p=time,day&m=cost.sum&dr=conversation:c1@conversation&col=none');
  });

  test('to one whose next level does not say its By is By that level’s own part, whatever the project above it opens', () => {
    expect(up('t=l8&by=pturn&m=cost.sum&dr=project:p1@project&dr=psession:s1@qweek&col=none', 0)).toBe('t=l8&by=psession&p=time,qweek&m=cost.sum&dr=project:p1@project&col=none');
    expect(up('t=qw&by=pturn&m=cost.sum&dr=project:p1&dr=psession:s1&col=none', 0)).toBe('t=qw&by=psession&m=cost.sum&dr=project:p1&col=none');
    expect(up('t=qw&by=pturn&m=cost.sum&dr=project:p1&dr=psession:s1&col=none', -1)).toBe('t=qw&by=project&m=cost.sum&col=none');
    // Not what the project opens, its Pilot sessions.
    expect(up('t=qw&by=conversation&m=cost.sum&dr=project:p1&dr=pturn:36&col=none', 0)).toBe('t=qw&by=pturn&m=cost.sum&dr=project:p1&col=none');
  });
});

test('a chip removed goes alone among the chips, the drawer’s row, its item and its call with it', () => {
  const chips = 't=qw&by=pturn&m=cost.sum&dr=project:p1@project&c=source:work&c=~model:opus&col=none&o=asc,cost.sum&d=items&sel=~&ig=conversation&it=conversation,c1&call=7';
  expect(writeState(unchipped(view(chips), 0))).toBe('t=qw&by=pturn&m=cost.sum&dr=project:p1@project&c=~model:opus&col=none&o=asc,cost.sum&d=items');
  expect(writeState(unchipped(view(chips), 1))).toBe('t=qw&by=pturn&m=cost.sum&dr=project:p1@project&c=source:work&col=none&o=asc,cost.sum&d=items');
});

test('a level is looked up in the view’s time and the levels down to it, a chip’s value in the view’s time alone', () => {
  expect(valuesNamed(view('t=all&by=pturn&m=calls.count&dr=project:p1@project&dr=psession:s1@psession&c=!source:chat,work&c=@outliers&col=model'))).toEqual([
    { dimension: 'project', value: 'p1', scope: 't=all&by=project&m=cost.sum&dr=project:p1@project&col=none' },
    { dimension: 'psession', value: 's1', scope: 't=all&by=project&m=cost.sum&dr=project:p1@project&dr=psession:s1@psession&col=none' },
    { dimension: 'source', value: 'chat', scope: 't=all&by=project&m=cost.sum&col=none' },
    { dimension: 'source', value: 'work', scope: 't=all&by=project&m=cost.sum&col=none' },
  ]);
});

describe('The scope’s words', () => {
  test('a level in the path says only the parts of its label no level before it said, and all of them where none is new', () => {
    expect(pathWords(['030_self_hosting_bugs · PilotApp to GA', '030_self_hosting_bugs · Phase 3', 'Phase 3'])).toEqual(['030_self_hosting_bugs · PilotApp to GA', 'Phase 3', 'Phase 3']);
    expect(pathWords(['Recipes', '#2 Sort the spices', 'Turn 1 · brief'])).toEqual(['Recipes', '#2 Sort the spices', 'Turn 1 · brief']);
  });

  const words = { dimensions: DIMENSIONS, measures: undefined, time: undefined };
  const label = (_: string, value: string | null) => (value === null ? '(none)' : value.toUpperCase());
  const pin = (values: (string | null)[], negated = false): Chip => ({ kind: 'pin', dimension: 'source', values, negated, marked: false });

  test('a chip names its values up to three, past that two and how many more, every value in its tooltip; a negated chip’s "is not" apart', () => {
    expect(chipText(chipWords(pin(['a', 'b', 'c']), label, words))).toBe('Source: A, B, C');
    const many = chipWords(pin(['a', 'b', 'c', 'd'], true), label, words);
    expect(many).toEqual({ on: 'Source', not: 'is not', what: ': A, B', more: '2 more', all: 'Source is not: A, B, C, D' });
    expect(chipText(many)).toBe('Source is not: A, B, 2 more');
    expect(chipWords(pin(['a']), label, words).all).toBeNull();
  });
});

describe('A quick filter’s name', () => {
  test('is its chip’s words whole up to the 60 characters a name takes, and past them cut to them with …', () => {
    const sixty = 'Pilot session: #2 Tidy the ride notes, #2 Sort the spices, a';
    expect(quickFilterName(sixty)).toBe(sixty);
    const cut = quickFilterName('Pilot session: #2 Tidy the ride notes, #2 Sort the spices again');
    expect(cut).toBe('Pilot session: #2 Tidy the ride notes, #2 Sort the spices a…');
    expect(cut).toHaveLength(60);
    // The space before the cut goes with it.
    expect(quickFilterName('Pilot session: #2 Tidy the ride notes, #2 Sort the spices, Project chat')).toBe('Pilot session: #2 Tidy the ride notes, #2 Sort the spices,…');
  });

  test('is at most as long as the server takes one', () => {
    const { components } = JSON.parse(readFileSync(join(import.meta.dirname, '../../../openapi-cache/openapi.json'), 'utf8')) as {
      components: { schemas: Record<string, { properties: { label: { maxLength: number } } }> };
    };
    const [added] = Object.entries(components.schemas).flatMap(([name, schema]) => (name.startsWith('AddQuickFilterSchema') ? [schema] : []));
    expect(QUICK_FILTER_NAME_LENGTH).toBe(added.properties.label.maxLength);
  });
});
