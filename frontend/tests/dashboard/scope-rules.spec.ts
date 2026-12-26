/**
 * The scope's rules on the page of a series' clicks and of a chip removed (F162.3, F162.4), held with
 * no page, the module being pure: an item's dot in a series pushes its own part's level; a point over
 * time sets the time to itself and steps the grain down, a weekday's or an hour's kept in a chip on
 * rows; a step back up puts back the next level's own part where that level does not say its By, and
 * over time the part the levels left open; the chart's window goes by a rule of its own
 * (`window-rules.spec.ts`); a chip removed lets go of the row, the item and the call, the sort staying.
 * A row's drill, the other steps back up and the scope's words are src/lib/dashboard/scope.test.ts's.
 * No browser, no backend.
 */

import { expect, test } from '@playwright/test';
import type { Catalogue } from '@/lib/dashboard/queries';
import { intoItem, timed, unchipped, upTo } from '@/lib/dashboard/scope';
import { readState, writeState } from '@/lib/dashboard/state';

type Dimension = NonNullable<Catalogue['dimensions']>[number];

/** A dimension of the catalogue's, as much of it as the rules read. */
function dimension(key: string, group: Dimension['group'], more: Partial<Dimension> = {}): Dimension {
  return { key, label: key, group, line: '', null: `(No ${key})`, facts: ['call'], values: null, one: null, many: null, next: null, next_null: null, next_held: null, base: null, focus: false, unit: null, ...more };
}

const DIMENSIONS = {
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
} as Catalogue;

const view = (written: string) => readState(written);

test.describe('A drill', () => {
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

test.describe('A click on a point over time', () => {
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

test.describe('A step back up the drill path', () => {
  const up = (written: string, index: number) => writeState(upTo(view(written), index, DIMENSIONS));

  test('to a series over time, from an item of any part, is By what the levels left open', () => {
    const turn = 't=l8&by=conversation&m=cost.sum';
    expect(up(`${turn}&dr=pturn:36@day&col=none`, -1)).toBe('t=l8&by=project&p=time,day&m=cost.sum&col=none');
    expect(up(`${turn}&dr=project:p1@project&dr=pturn:36@day&col=none`, 0)).toBe('t=l8&by=psession&p=time,day&m=cost.sum&dr=project:p1@project&col=none');
    expect(up(`${turn}&dr=project:~@project&dr=pturn:36@day&col=none`, 0)).toBe('t=l8&by=sitting&p=time,day&m=cost.sum&dr=project:~@project&col=none');
    // A part that opens nothing the catalogue says is its own.
    expect(up(`${turn}&dr=conversation:c1@conversation&dr=pturn:36@day&col=none`, 0)).toBe('t=l8&by=conversation&p=time,day&m=cost.sum&dr=conversation:c1@conversation&col=none');
  });

  test('to one whose next level does not say its By is By that level’s own part, whatever the project above it opens', () => {
    expect(up('t=l8&by=pturn&m=cost.sum&dr=project:p1@project&dr=psession:s1@qweek&col=none', 0)).toBe(
      't=l8&by=psession&p=time,qweek&m=cost.sum&dr=project:p1@project&col=none',
    );
    expect(up('t=qw&by=pturn&m=cost.sum&dr=project:p1&dr=psession:s1&col=none', 0)).toBe('t=qw&by=psession&m=cost.sum&dr=project:p1&col=none');
    expect(up('t=qw&by=pturn&m=cost.sum&dr=project:p1&dr=psession:s1&col=none', -1)).toBe('t=qw&by=project&m=cost.sum&col=none');
  });
});

test('a chip removed goes alone among the chips, the drawer’s row, its item and its call with it', () => {
  const chips = 't=qw&by=pturn&m=cost.sum&dr=project:p1@project&c=source:work&c=~model:opus&col=none&o=asc,cost.sum&d=items&sel=~&ig=conversation&it=conversation,c1&call=7';
  expect(writeState(unchipped(view(chips), 0))).toBe('t=qw&by=pturn&m=cost.sum&dr=project:p1@project&c=~model:opus&col=none&o=asc,cost.sum&d=items');
  expect(writeState(unchipped(view(chips), 1))).toBe('t=qw&by=pturn&m=cost.sum&dr=project:p1@project&c=source:work&col=none&o=asc,cost.sum&d=items');
});
