/**
 * Where the person was last in each entry of the navigation (last-places.ts), by the page's own list of the apps. That
 * a tab keeps it through a reload is tests/shell/entries.spec.ts's.
 */

import { beforeEach, expect, test } from 'vitest';
import { browserHistory, move, placeNow } from '@/lib/address';
import { ENTRIES } from '@/lib/apps';
import { lastPlaceIn } from '@/lib/last-places';

const last = () => ENTRIES.map(lastPlaceIn);

/** The app writes this address, in the place of the one that is there or as an addition. */
const writes = (href: string, adds = false) => move({ known: placeNow().move, adds, href, note: {}, key: href });

beforeEach(({ onTestFinished }) => {
  const { href } = window.location;
  onTestFinished(() => window.history.replaceState(null, '', href));
});

test('each entry has the last address that was in it, and its own before there was one', () => {
  expect(last()).toEqual(['/projects', '/projects/chat', '/projects/dashboard']);

  browserHistory.push('/projects/moss?by=age#log/{a}', { note: { deck: 2 } });
  expect(last()).toEqual(['/projects/moss?by=age#log/{a}', '/projects/chat', '/projects/dashboard']);

  // A frame's own move, and one to a page that is in no entry.
  writes('/projects/chat/7', true);
  browserHistory.push('/nobodys', {});
  expect(last()).toEqual(['/projects/moss?by=age#log/{a}', '/projects/chat/7', '/projects/dashboard']);
});

test('an old address that the app writes anew as another entry’s is no place in the first, which leads to where the person was before', () => {
  browserHistory.push('/projects#chat/7', {});
  writes('/projects/chat/7');
  expect(last()).toEqual(['/projects', '/projects/chat/7', '/projects/dashboard']);

  browserHistory.push('/projects/moss', {});
  // As one is that is typed into the open page.
  browserHistory.push('/projects/moss#dash/work', {});
  writes('/projects/dashboard#work');
  expect(last()).toEqual(['/projects/moss', '/projects/chat/7', '/projects/dashboard#work']);
});

test('it is none either where the person had gone on before the app answered, and came back', () => {
  browserHistory.push('/projects/moss', {});
  browserHistory.push('/projects/moss#chat/7', {});
  browserHistory.push('/nobodys', {});
  expect(last()[0]).toBe('/projects/moss#chat/7');

  browserHistory.push(last()[0], {});
  writes('/projects/chat/7');
  expect(last()[0]).toBe('/projects/moss');
});

test('what the app wrote itself is a place, whatever it writes after that', () => {
  // The project behind the chat of an old address first, and then the chat.
  browserHistory.push('/projects/moss#chat/7', {});
  writes('/projects/moss');
  writes('/projects/chat/7');
  expect(last().slice(0, 2)).toEqual(['/projects/moss', '/projects/chat/7']);

  // The home in the place of an old address, and the chat over it, as on a phone.
  browserHistory.push('/projects/fern#chat/8', {});
  writes('/projects');
  writes('/projects/chat/8', true);
  expect(last().slice(0, 2)).toEqual(['/projects', '/projects/chat/8']);

  // One that the app opens over the address that the page was led to.
  browserHistory.push('/projects/fern', {});
  writes('/projects/chat/9', true);
  expect(last().slice(0, 2)).toEqual(['/projects/fern', '/projects/chat/9']);
});
