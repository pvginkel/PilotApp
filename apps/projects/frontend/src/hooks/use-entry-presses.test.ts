/**
 * Where a press on the app's entries in the shell's navigation leads (F160.4, F175.2, F175.6), by the address that the
 * shell asks with: as the shell's words have a way. That the shell goes there is tests/shell/addresses.spec.ts's.
 */

import { expect, test } from 'vitest';
import { wayBy } from '@/hooks/use-entry-presses';

/** Where the screens' tabs lead from an item of a project's, the dashboard left at a view. */
const AT = '/projects/camping/items/3';
const TABS = { projects: AT, chat: `${AT}#chat/`, dashboard: `${AT}#dash/t1/t=qw` };

test.each([
  ['/projects', { href: AT, note: {}, adds: true }],
  ['/projects/chat', { href: '/projects/chat', note: { behind: AT }, adds: true }],
  ['/projects/dashboard', { href: '/projects/dashboard#t1/t=qw', note: { behind: AT }, adds: true }],
])('off a phone %s leads where the screen’s own tab does, in an entry of its own with the path behind it', (entry, way) => {
  expect(wayBy(entry, false, TABS, {})).toEqual(way);
});

test('on a phone Chat lies over the home, and Projects is the way back to it, or takes Chat’s place where it lies on no home', () => {
  const tabs = { projects: '/', chat: '/#chat/', dashboard: '/#dash' };
  expect(wayBy('/projects/chat', true, tabs, {})).toEqual({ href: '/projects/chat', note: { overHome: true, behind: '/' }, adds: true });
  expect(wayBy('/projects', true, tabs, { overHome: true })).toBe('back');
  expect(wayBy('/projects', true, tabs, {})).toEqual({ href: '/projects', note: {}, adds: false });
});

test('an address that is no entry of the app’s is left to the shell', () => {
  expect(wayBy('/harbour', false, TABS, {})).toBeUndefined();
});
