/** Where a press on an entry leads (use-entry-press.ts), by what the entry's app says, if anything, and whether it is the one that shows. */

import { createMemoryHistory } from '@tanstack/react-router';
import type { Way } from 'pilot-core-frame';
import { expect, test } from 'vitest';
import { goBy } from '@/hooks/use-entry-press';

const LIST: Way = { href: '/harbour/ships', note: { overHome: true }, adds: true };
const HOME: Way = { href: '/harbour', note: {}, adds: false };

/** The entries of the history after a press on a page that has two, the newest shown, and which of them shows. */
function after(way: Way | undefined, shown: boolean) {
  const history = createMemoryHistory({ initialEntries: ['/first', '/second'] });
  goBy(history, way, shown, '/harbour/ships/7');
  const { href, state } = history.location;
  return { href, note: state.note, index: state.__TSR_index, entries: history.length };
}

test.each([
  ['an app that says nothing', undefined, true, { href: '/harbour/ships/7', note: undefined, index: 2, entries: 3 }],
  ['an app that names an address', LIST, true, { href: '/harbour/ships', note: { overHome: true }, index: 2, entries: 3 }],
  ['an app that names one in place', HOME, true, { href: '/harbour', note: {}, index: 1, entries: 2 }],
  ['an app that says Back', 'back', true, { href: '/first', note: undefined, index: 0, entries: 2 }],
  ['an app out of view that names one in place, which adds it', HOME, false, { href: '/harbour', note: {}, index: 2, entries: 3 }],
  ['an app out of view that says Back, which has none', 'back', false, { href: '/harbour/ships/7', note: undefined, index: 2, entries: 3 }],
] as [string, Way | undefined, boolean, object][])('%s', (_, way, shown, expected) => {
  expect(after(way, shown)).toEqual(expected);
});
