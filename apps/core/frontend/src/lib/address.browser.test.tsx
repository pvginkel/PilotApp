/**
 * The address bar and the browser's history (address.ts): an address is kept as it was written, with a real router
 * over it, where the page is, as a frame is told it, and what a frame asks of the two. The routes are the test's own.
 */

import { createMemoryHistory, createRootRoute, createRouter, RouterProvider } from '@tanstack/react-router';
import type { Move } from 'pilot-core-frame';
import { expect, test, type TestContext } from 'vitest';
import { render } from 'vitest-browser-react';
import { historyOfBrowser, placesOf } from '@/lib/address';

/** The history of a page opened at `address`, in an entry over all that earlier tests left, and the test's own page put back at its end. */
function opened({ onTestFinished }: TestContext, address: string, state: unknown = null) {
  const before = { href: window.location.href, state: window.history.state as unknown };
  window.history.pushState(state, '', address);
  const history = historyOfBrowser();
  onTestFinished(() => {
    history.destroy();
    window.history.replaceState(before.state, '', before.href);
  });
  return { history, ...placesOf(history, 'opened') };
}

const written = () => window.location.href.slice(window.location.origin.length);

/** A move in a frame that knew the shell's move `known`. */
const moved = (known: number, over: Partial<Move>): Move => ({ known, adds: true, href: '/harbour/ships', note: {}, key: 'ships', ...over });

test.for([
  '/harbour',
  '/harbour/',
  '/harbour/a%20ship/%7B7%7D',
  '/harbour/ships?q=a+b&n=01&wind=%22W%22&empty=#log',
  '/harbour#log/{a}/%7Bb%7D/%C3%A9%20/%2F',
])('the router leaves %s in the address bar as it was written', async (address, context) => {
  const { history, placeNow } = opened(context, address);
  const routeTree = createRootRoute({ component: () => <p>Drawn</p>, notFoundComponent: () => <p>Drawn</p> });
  const screen = await render(<RouterProvider router={createRouter({ routeTree, history })} />);
  await expect.element(screen.getByText('Drawn')).toBeVisible();

  // The browser hears of a move a turn later.
  await new Promise((done) => requestAnimationFrame(done));
  expect(written()).toBe(address);
  expect(history.location.href).toBe(address);
  expect(placeNow()).toMatchObject({ href: address, move: 0, arrival: 'opened' });
});

test('each move has the next number, and says how the person came to where they are', () => {
  // One of the memory's, which is there at once.
  const history = createMemoryHistory({ initialEntries: ['/harbour'] });
  const { loadedAt, placeNow } = placesOf(history, 'reloaded');
  const first = placeNow();
  expect(first).toEqual({ move: 0, href: '/harbour', note: {}, key: expect.any(String), index: 0, arrival: 'reloaded' });
  expect(loadedAt).toBe(0);

  history.push('/harbour/ships#%7B7%7D', { note: { log: ['Rain'] } });
  expect(placeNow()).toEqual({ move: 1, href: '/harbour/ships#%7B7%7D', note: { log: ['Rain'] }, key: expect.any(String), index: 1, arrival: 'moved' });
  history.replace('/harbour/charts', {});
  const third = placeNow();
  expect(third).toMatchObject({ move: 2, href: '/harbour/charts', note: {}, index: 1, arrival: 'moved' });
  expect(third.key).not.toBe(first.key);

  history.back();
  expect(placeNow()).toEqual({ ...first, move: 3, arrival: 'returned' });
  history.forward();
  expect(placeNow()).toEqual({ ...third, move: 4, arrival: 'returned' });
});

test('a move in a frame is in the browser’s history at once, by its key and with its note, and is none of the page’s', (context) => {
  const { history, move, placeNow } = opened(context, '/harbour');
  const entries = window.history.length;
  const heard: string[] = [];
  history.subscribe(({ location }) => heard.push(location.href));

  // One is as good as another to the page, one with the router's own words in it too.
  const note = { log: ['Rain'], key: 'mast', __TSR_index: 40, typed: true };
  move(moved(0, { href: '/harbour/ships?by=mast#log/{a}', note }));

  expect(written()).toBe('/harbour/ships?by=mast#log/{a}');
  expect(window.history.length).toBe(entries + 1);
  expect(window.history.state).toEqual({ note, key: 'ships', __TSR_key: 'ships', __TSR_index: 1 });
  const place = { move: 0, href: '/harbour/ships?by=mast#log/{a}', note, key: 'ships', index: 1, arrival: 'moved' };
  expect(placeNow()).toEqual(place);

  // Three in one go stay three.
  move(moved(0, { adds: false, href: '/harbour', key: 'home' }));
  move(moved(0, { key: 'list', note: { overHome: true } }));
  move(moved(0, { href: '/harbour/ships/7', key: 'seven' }));
  expect(window.history.length).toBe(entries + 3);
  expect(placeNow()).toEqual({ ...place, href: '/harbour/ships/7', note: {}, key: 'seven', index: 3 });
  expect(heard).toEqual(['/harbour/ships?by=mast#log/{a}', '/harbour', '/harbour/ships', '/harbour/ships/7']);

  // The page's own next one has the next number.
  history.push('/harbour/charts', {});
  expect(placeNow()).toMatchObject({ move: 1, note: {}, index: 4, arrival: 'moved' });
});

test('what a frame asks that knew an older move than the last is dropped', async (context) => {
  const { history, move, go, follow, placeNow } = opened(context, '/harbour');
  history.push('/harbour/charts', {});
  history.flush();
  const place = placeNow();
  const entries = window.history.length;

  move(moved(0, {}));
  move(moved(0, { adds: false }));
  follow({ known: 0, adds: true, href: '/lighthouse' });
  follow({ known: 0, adds: false, href: '/lighthouse' });
  go({ known: 0, entries: -1 });
  // A step back that was asked for would come before this one, which leads there too.
  const back = new Promise((resolve) => window.addEventListener('popstate', resolve, { once: true }));
  expect(placeNow()).toBe(place);
  expect(written()).toBe('/harbour/charts');
  expect(window.history.length).toBe(entries);

  go({ known: 1, entries: -1 });
  await back;
  expect(placeNow()).toMatchObject({ move: 2, href: '/harbour', index: 0, arrival: 'returned' });
});

test('a link out of an app is a move of the page’s own, as an addition or in the place of the entry', async (context) => {
  const { follow, placeNow } = opened(context, '/harbour');
  const entries = window.history.length;

  follow({ known: 0, adds: true, href: '/lighthouse/lamp' });
  expect(placeNow()).toMatchObject({ move: 1, href: '/lighthouse/lamp', note: {}, index: 1, arrival: 'moved' });
  await expect.poll(() => window.history.length).toBe(entries + 1);

  follow({ known: 1, adds: false, href: '/profile' });
  expect(placeNow()).toMatchObject({ move: 2, href: '/profile', index: 1 });
  await expect.poll(written).toBe('/profile');
  expect(window.history.length).toBe(entries + 1);
});

test('an address typed into the open page is an entry over the one before, and says so at each return, until somebody writes there', async (context) => {
  const { history, move, placeNow } = opened(context, '/harbour');
  history.push('/harbour/ships', {});
  history.flush();

  // As the browser adds it.
  window.location.hash = '#log/{a}';
  await expect.poll(placeNow).toMatchObject({ move: 2, href: '/harbour/ships#log/{a}', note: {}, index: 2, arrival: 'typed' });
  const { key } = placeNow();
  expect(window.history.state).toMatchObject({ __TSR_key: key, __TSR_index: 2 });

  history.push('/harbour/charts', {});
  history.flush();
  expect(placeNow()).toMatchObject({ index: 3, arrival: 'moved' });
  history.back();
  await expect.poll(placeNow).toMatchObject({ move: 4, key, index: 2, arrival: 'typed' });

  move(moved(4, { adds: false, href: '/harbour/ships', key: 'written' }));
  history.push('/harbour/charts', {});
  history.flush();
  history.back();
  await expect.poll(placeNow).toMatchObject({ move: 6, key: 'written', arrival: 'returned' });
});

test('an entry whose address was typed is as any other once the page is loaded at it', (context) => {
  const { loadedAt, placeNow } = opened(context, '/harbour#log', { key: 'log', __TSR_key: 'log', __TSR_index: 4, typed: true });

  expect(loadedAt).toBe(4);
  expect(placeNow()).toMatchObject({ key: 'log', index: 4 });
  expect(window.history.state).toEqual({ key: 'log', __TSR_key: 'log', __TSR_index: 4 });
});
