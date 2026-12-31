/**
 * The apps by their list (apps.ts): which address is whose, and in which entry of the navigation; and the list itself,
 * which the page is built with. That the page server's routes fit it is tests/nginx.spec.ts's.
 */

import { expect, test } from 'vitest';
import { appAt, APPS, ENTRIES, entryAt, type ListedApp } from './apps';

const app = (name: string, ...entries: string[]): ListedApp => ({
  name,
  title: name,
  address: `/${name}`,
  page: `/ui/${name}`,
  entries: entries.map((address) => ({ title: address, address, phone: true, icon: '<svg/>' })),
});
const LISTED = [app('harbour', '/harbour', '/harbour/ships'), app('ferry', '/ferry')];
const LISTED_ENTRIES = LISTED.flatMap(({ entries }) => entries);

test.each([
  ['/harbour', 'harbour', '/harbour'],
  ['/harbour/', 'harbour', '/harbour'],
  ['/harbour/log/3', 'harbour', '/harbour'],
  ['/harbour/ships', 'harbour', '/harbour/ships'],
  ['/harbour/ships/7', 'harbour', '/harbour/ships'],
  ['/harbour/shipshape', 'harbour', '/harbour'],
  ['/ferry/noon', 'ferry', '/ferry'],
  ['/', undefined, undefined],
  ['/harbours', undefined, undefined],
  ['/ui/harbour', undefined, undefined],
])('%s is in the app %s, at the entry %s', (path, name, entry) => {
  expect(appAt(path, LISTED)?.name).toBe(name);
  expect(entryAt(path, LISTED_ENTRIES)?.address).toBe(entry);
});

test('the page is built with Projects and its three entries, the dashboard not for a phone', () => {
  expect(APPS.map(({ name, title, address, page }) => ({ name, title, address, page }))).toEqual([
    { name: 'projects', title: 'Projects', address: '/projects', page: '/ui/projects' },
  ]);
  expect(ENTRIES.map(({ title, address, phone, badge }) => [title, address, phone, badge])).toEqual([
    ['Projects', '/projects', true, undefined],
    ['Chat', '/projects/chat', true, { entry: 'chat', dot: 'Unread reply', says: 'a reply unread' }],
    ['Dashboard', '/projects/dashboard', false, undefined],
  ]);
});
