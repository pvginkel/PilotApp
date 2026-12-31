/**
 * Where the person was last in each entry of the navigation (last-places.ts), by the page's own list of the apps. That
 * a tab keeps it through a reload is tests/shell/entries.spec.ts's.
 */

import { expect, test } from 'vitest';
import { browserHistory, move, placeNow } from '@/lib/address';
import { ENTRIES } from '@/lib/apps';
import { lastPlaceIn } from '@/lib/last-places';

test('each entry has the last address that was in it, and its own before there was one', ({ onTestFinished }) => {
  const { href } = window.location;
  onTestFinished(() => window.history.replaceState(null, '', href));
  const last = () => ENTRIES.map(lastPlaceIn);
  expect(last()).toEqual(['/projects', '/projects/chat', '/projects/dashboard']);

  browserHistory.push('/projects/moss?by=age#log/{a}', { note: { deck: 2 } });
  expect(last()).toEqual(['/projects/moss?by=age#log/{a}', '/projects/chat', '/projects/dashboard']);

  // A frame's own move, and one to a page that is in no entry.
  move({ known: placeNow().move, adds: true, href: '/projects/chat/7', note: {}, key: 'seven' });
  browserHistory.push('/nobodys', {});
  expect(last()).toEqual(['/projects/moss?by=age#log/{a}', '/projects/chat/7', '/projects/dashboard']);
});
