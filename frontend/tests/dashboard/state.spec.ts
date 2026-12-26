/**
 * What each read of the page's is keyed by, of a view's state (F159), over the forms of the file of
 * states (F154.2, `backend/dashboard-states/states.json`): a row selected, its grain picked, an item
 * opened and a call selected ask nothing but the drawer's list, and each read is keyed by the parts it
 * is read of, a state of its own. How a state is read and written, and that its look-only parts ask
 * nothing, are src/lib/dashboard/state.test.ts's. No browser, no backend and no test suite lock: the
 * module the page reads and writes a state through is pure.
 */

import { readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { expect, test } from '@playwright/test';
import { answerKey, countsKey, eventsKey, formKey, itemsKey, readState, scopeKey, writeState, type ViewState } from '@/lib/dashboard/state';

const FILE = resolve(
  dirname(fileURLToPath(import.meta.url)),
  '../../../backend/dashboard-states/states.json',
);

interface Entry {
  about: string;
  state: string;
  normal?: string;
  look?: string[];
}

const ENTRIES = (JSON.parse(readFileSync(FILE, 'utf-8')) as { states: Entry[] }).states;

/** The entries that read, each with its normal form and its look-only parts. */
const READING = ENTRIES.flatMap(({ about, state, normal, look }) =>
  normal === undefined || look === undefined ? [] : [{ about, state, normal, look }],
);

/** What each read of the page's is keyed by, and the form it asks the server for. */
const keysOf = (state: ViewState) => [answerKey, eventsKey, countsKey, scopeKey, formKey].map((key) => key(state));

test('a row selected, its grain picked, an item opened and a call selected, each on its own, ask nothing but the drawer’s list, which a call selected does not', () => {
  for (const { about, normal } of READING) {
    const state = readState(normal);
    const changes = [
      { ...state, selected: state.selected === null ? { value: 'p1' } : null },
      { ...state, itemGrain: state.itemGrain === null ? 'conversation' : null },
      { ...state, item: { grain: 'conversation', key: 'another' } },
      { ...state, item: { grain: 'conversation', key: '7' }, call: (state.call ?? 0) + 1 },
    ];
    for (const changed of changes) {
      expect(writeState(changed), about).not.toBe(normal);
      expect(keysOf(changed), about).toEqual(keysOf(state));
    }
    const [row, grain, item] = changes.map(itemsKey);
    expect(new Set([itemsKey(state), row, grain, item]).size, about).toBe(4);
    expect(itemsKey({ ...changes[3], call: 99 }), about).toBe(itemsKey(changes[3]));
  }
});

test('each read is keyed by the parts it is read of, a state of its own', () => {
  const rest = 'dr=project:p1@project&c=source:chat&b=misses';
  const figures = 'm=cost.sum&m=calls.count';
  const whole = (presentation: string) => readState(`t=all&by=psession${presentation}&${figures}&${rest}&col=model&o=asc,cost.sum&d=items&sel=s1&ig=conversation&it=conversation,7&call=3&f=project:p1&rel=1&roll=5,5&lit=opus&z=1,2`);

  expect(answerKey(whole(''))).toBe(`t=all&by=psession&${figures}&${rest}&col=model&o=asc,cost.sum&f=project:p1`);
  for (const presentation of ['&p=table', '&p=lanes']) expect(answerKey(whole(presentation))).toBe(answerKey(whole('')));
  for (const presentation of ['&p=order', '&p=time,day']) {
    expect(answerKey(whole(presentation))).toBe(`t=all&by=psession${presentation}&${figures}&${rest}&col=model&f=project:p1&roll=5,5`);
    expect(countsKey(whole(presentation))).toBe(`t=all&by=psession&${figures}&${rest}`);
    expect(scopeKey(whole(presentation))).toBe(`t=all&${rest}`);
  }
  // The drawer's list takes its grain from the first measure alone, and its row from a series' points.
  const listed = 'sel=s1&ig=conversation&it=conversation,7&f=project:p1';
  for (const presentation of ['', '&p=table', '&p=lanes']) expect(itemsKey(whole(presentation))).toBe(`t=all&by=psession&m=cost.sum&${rest}&${listed}`);
  for (const presentation of ['&p=order', '&p=time,day']) expect(itemsKey(whole(presentation))).toBe(`t=all&by=psession${presentation}&m=cost.sum&${rest}&${listed}`);
  // The band's length is the page's to write: a series is asked again, the server for no form.
  const longer = { ...whole('&p=order'), roll: { read: 20, before: 30 } };
  expect(answerKey(longer)).not.toBe(answerKey(whole('&p=order')));
  expect(formKey(longer)).toBe(formKey(whole('&p=order')));
});
