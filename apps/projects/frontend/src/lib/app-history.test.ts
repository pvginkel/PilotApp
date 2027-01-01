/**
 * The app's addresses and the address bar's, by the history that stands between them (F160.3, F175.2). The bar's own
 * history is the router's in memory: what comes to it from outside, a link, a typed address, Back, is done to that one,
 * and what the app does to the app's. What the browser itself does with an address typed is tests/shell/addresses.spec.ts's.
 */

import { createMemoryHistory, type RouterHistory } from '@tanstack/react-router';
import type { Arrival } from 'pilot-core-frame';
import { expect, test } from 'vitest';
import { appHistory, loadedAt } from '@/lib/app-history';

/** What an entry keeps, without what the router has there of its own. */
const keptIn = ({ location }: RouterHistory) => Object.fromEntries(Object.entries(location.state).filter(([name]) => name !== 'key' && !name.startsWith('__TSR_')));

/** The app's history, in a page that was opened at the last of `entries`, over the bar's. */
function openedAt(...entries: string[]) {
  return over(createMemoryHistory({ initialEntries: entries }));
}

/** The app's history, in a page that is loaded where the `bar` is, which the person came to as `arrival` says. */
function over(bar: RouterHistory, arrival: Arrival = 'opened') {
  const app = appHistory({ history: bar, arrival: () => arrival, loadedAt: bar.location.state.__TSR_index });
  arrival = 'moved';
  const heard: string[] = [];
  app.subscribe(({ location, action }) => heard.push(`${action.type} ${location.href}`));
  return {
    bar,
    app,
    /** Each that the router heard, and where the history was then. */
    heard,
    /** Somebody types `href` into the open page. */
    type(href: string) {
      arrival = 'typed';
      bar.push(href);
      arrival = 'moved';
    },
  };
}

test.each([
  ['/projects', '/'],
  ['/projects?q=1', '/?q=1'],
  ['/projects/camping', '/projects/camping'],
  ['/projects/camping/items/3-the-tent', '/projects/camping/items/3-the-tent'],
  ['/projects/chatter', '/projects/chatter'],
  ['/projects/dashboards/items/3', '/projects/dashboards/items/3'],
  ['/projects/camping#D2', '/projects/camping#D2'],
  ['/profile', '/profile'],
  ['/projects/chat', '/#chat/'],
  ['/projects/chat/new', '/#chat/new'],
  ['/projects/chat/5f2', '/#chat/5f2'],
  ['/projects/dashboard', '/#dash'],
  ['/projects/dashboard#t1', '/#dash/t1'],
  ['/projects/dashboard#t1/t=qw&c=repo:org%2Fname', '/#dash/t1/t=qw&c=repo:org%2Fname'],
  ['/projects/dashboard#t=qw&by=project', '/#dash/t=qw&by=project'],
])('a page loaded at %s is at %s for the app, and the address stays as it is', (href, inside) => {
  const { bar, app } = openedAt(href);
  expect(app.location.href).toBe(inside);
  expect(app.location.pathname + app.location.search + app.location.hash).toBe(inside);
  expect(bar.location.href).toBe(href);
  expect(app.createHref(inside)).toBe(href);
  expect(bar.length).toBe(1);
});

test.each([
  ['/', '/projects', '/'],
  ['/#chat/', '/projects/chat', '/#chat/'],
  ['/#chat/5f2', '/projects/chat/5f2', '/#chat/5f2'],
  ['/#dash', '/projects/dashboard', '/#dash'],
  ['/#dash/t=qw&by=project', '/projects/dashboard#t=qw&by=project', '/#dash/t=qw&by=project'],
  ['/projects#chat/5f2', '/projects/chat/5f2', '/#chat/5f2'],
  ['/projects/camping#chat/new', '/projects/chat/new', '/projects/camping#chat/new'],
  ['/projects/camping/items/3#dash/t1/t=qw', '/projects/dashboard#t1/t=qw', '/projects/camping/items/3#dash/t1/t=qw'],
  ['/projects/chat/5f2#dash/t1', '/projects/dashboard#t1', '/#dash/t1'],
  ['/projects/dashboard#chat/5f2', '/projects/chat/5f2', '/#chat/5f2'],
  ['/projects/dashboard#dash/t1', '/projects/dashboard#t1', '/#dash/t1'],
  ['/projects/chat/', '/projects/chat', '/#chat/'],
  ['/projects/chat/5f2?from=mail', '/projects/chat/5f2', '/#chat/5f2'],
])('a page loaded at %s has %s in the bar, in its place, and is at %s for the app', (href, inBar, inside) => {
  const { bar, app } = openedAt('/projects/before', href);
  expect(bar.location.href).toBe(inBar);
  expect(app.location.href).toBe(inside);
  expect(bar.length).toBe(2);
  expect(keptIn(app)).toEqual({});

  // Loaded again at the address that it has now, it is there as it was.
  const again = over(bar);
  expect(again.app.location.href).toBe(inside);
  expect(bar.location.href).toBe(inBar);
});

test('what the app moves to is in the bar in its form, each entry with what the app keeps there, and the path behind Chat and the dashboard comes back with Back', () => {
  const { bar, app, heard } = openedAt('/projects/camping/items/3');

  app.push('/projects/camping/items/3#chat/', { overHome: true });
  expect(bar.location.href).toBe('/projects/chat');
  app.replace('/projects/camping/items/3#chat/5f2', app.location.state);
  expect(bar.location.href).toBe('/projects/chat/5f2');
  app.push('/projects/recipes#dash/t1/t=qw', {});
  expect(bar.location.href).toBe('/projects/dashboard#t1/t=qw');
  app.push('/', {});
  expect(bar.location.href).toBe('/projects');
  expect(bar.length).toBe(4);

  app.back();
  expect(app.location.href).toBe('/projects/recipes#dash/t1/t=qw');
  expect(keptIn(app)).toEqual({});
  app.back();
  expect(app.location.href).toBe('/projects/camping/items/3#chat/5f2');
  // The app hears nothing of the path that the entry keeps.
  expect(keptIn(app)).toEqual({ overHome: true });
  app.back();
  expect(app.location.href).toBe('/projects/camping/items/3');
  expect(heard.slice(-3)).toEqual([
    'BACK /projects/recipes#dash/t1/t=qw',
    'BACK /projects/camping/items/3#chat/5f2',
    'BACK /projects/camping/items/3',
  ]);
});

test('a page loaded again at Chat or the dashboard has the path behind it that it had', () => {
  const { bar, app } = openedAt('/projects/camping');
  app.push('/projects/camping#chat/5f2', {});
  expect(over(bar).app.location.href).toBe('/projects/camping#chat/5f2');
  app.push('/projects/recipes/handbook#dash/t1', {});
  expect(over(bar).app.location.href).toBe('/projects/recipes/handbook#dash/t1');
});

test('a link to Chat or the dashboard that the open page is led to has the page’s last path behind it, and keeps that one', () => {
  const { bar, app } = openedAt('/projects/camping');
  app.push('/projects/recipes', {});

  bar.push('/projects/dashboard#t=qw');
  expect(app.location.href).toBe('/projects/recipes#dash/t=qw');
  bar.push('/projects/chat/5f2');
  expect(app.location.href).toBe('/projects/recipes#chat/5f2');

  app.push('/projects/camping', {});
  app.go(-2);
  expect(app.location.href).toBe('/projects/recipes#dash/t=qw');
});

test('an old address typed into the open page takes the new form in its place, of which the router hears once, and is typed until the app writes there', () => {
  const { bar, app, heard, type } = openedAt('/projects/camping');

  type('/projects/camping#chat/5f2');
  expect(bar.location.href).toBe('/projects/chat/5f2');
  expect(bar.length).toBe(2);
  expect(heard).toEqual(['PUSH /projects/camping#chat/5f2']);
  expect(app.location.state.typed).toBe(true);

  // While the bar is at a new address, Chat's or the dashboard's.
  type('/projects/chat/5f2#dash/t1');
  expect(app.location.href).toBe('/projects/camping#dash/t1');
  expect(bar.location.href).toBe('/projects/dashboard#t1');
  type('/projects/dashboard#chat/');
  expect(app.location.href).toBe('/projects/camping#chat/');
  expect(bar.location.href).toBe('/projects/chat');
  expect(bar.length).toBe(4);

  // Back at the first it is typed still, and no longer once the app has written there, what it keeps taken along or not.
  app.go(-2);
  expect(app.location.href).toBe('/projects/camping#chat/5f2');
  expect(app.location.state.typed).toBe(true);
  app.replace(app.location.href, { ...app.location.state, overList: true });
  expect(keptIn(app)).toEqual({ overList: true });
});

test('a view typed behind the dashboard’s new address is the dashboard’s, and typed', () => {
  const { bar, app, type } = openedAt('/projects/camping');
  app.push('/projects/camping#dash/t1/t=qw', {});
  type('/projects/dashboard#t1/t=all');
  expect(app.location.href).toBe('/projects/camping#dash/t1/t=all');
  expect(bar.location.href).toBe('/projects/dashboard#t1/t=all');
  expect(app.location.state.typed).toBe(true);
});

test('a page loaded again at an address that was typed is at one that is typed no longer', () => {
  const { bar, type } = openedAt('/projects/camping');
  type('/projects/camping#chat/5f2');
  const { app } = over(bar);
  expect(app.location.href).toBe('/projects/camping#chat/5f2');
  expect(keptIn(app)).toEqual({});
});

test('what an entry kept under an old address it keeps under the new one', () => {
  const bar = createMemoryHistory({ initialEntries: ['/projects/camping'] });
  bar.push('/projects/camping#chat/5f2', { overList: true });
  const { app } = over(bar);
  expect(bar.location.href).toBe('/projects/chat/5f2');
  expect(keptIn(app)).toEqual({ overList: true });
});

test.each([
  ['/projects/camping#chat/5f2', ['/projects/camping', '/projects/chat/5f2']],
  ['/projects/camping/items/3?from=mail#dash/t1', ['/projects/camping/items/3?from=mail', '/projects/dashboard#t1']],
  ['/projects#chat/', ['/projects', '/projects/chat']],
  // Behind Chat's own address nobody was at a project.
  ['/projects/chat/5f2#dash/t1', ['/projects/dashboard#t1']],
])('the old address %s has the path that it is behind in the bar first, by itself, and then the new form', (href, written) => {
  const bar = createMemoryHistory({ initialEntries: [href] });
  const heard: string[] = [];
  bar.subscribe(({ location, action }) => heard.push(`${action.type} ${location.href}`));
  over(bar);
  expect(heard).toEqual(written.map((each) => `REPLACE ${each}`));
});

test('the entry that a reload loaded the page at says so, on a return to it too, until something is written there', () => {
  const bar = createMemoryHistory({ initialEntries: ['/projects/camping/items/3'] });
  const { app } = over(bar, 'reloaded');
  expect(app.location.state.reloaded).toBe(true);

  app.push('/projects/camping', { ...app.location.state, overHome: true });
  expect(keptIn(app)).toEqual({ overHome: true });
  app.back();
  expect(app.location.state.reloaded).toBe(true);
  // The bar's entry has nothing of it, so that a page opened there later isn't one that was loaded again.
  expect(keptIn(bar)).toEqual({});
  app.replace('/projects/camping/items/3', app.location.state);
  expect(app.location.state.reloaded).toBeUndefined();

  expect(over(createMemoryHistory({ initialEntries: ['/projects/camping'] })).app.location.state.reloaded).toBeUndefined();
});

test('the history says at which entry the page was loaded, and one that doesn’t has none of an earlier page’s', () => {
  const { app } = openedAt('/projects/before', '/projects/camping');
  app.push('/projects/camping/items/3', {});
  expect(loadedAt(app)).toBe(1);
  expect(loadedAt(createMemoryHistory({ initialEntries: ['/a', '/b'] }))).toBe(0);
});
