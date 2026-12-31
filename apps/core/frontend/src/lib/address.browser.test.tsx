/**
 * The address bar and the browser's history (address.ts) with a real router over them: an address is kept as it was
 * written, and where the page is, as a frame is told it. The routes are the test's own.
 */

import { createBrowserHistory, createMemoryHistory, createRootRoute, createRouter, RouterProvider } from '@tanstack/react-router';
import { expect, test, type TestContext } from 'vitest';
import { render } from 'vitest-browser-react';
import { keptAsWritten, placesOf } from '@/lib/address';

/** The history of a page opened at `address` with a router on it, which has drawn, and the test's own page put back at its end. */
async function opened({ onTestFinished }: TestContext, address: string) {
  const { href, state } = { href: window.location.href, state: window.history.state as unknown };
  window.history.replaceState(null, '', address);
  const history = keptAsWritten(createBrowserHistory());
  onTestFinished(() => {
    history.destroy();
    window.history.replaceState(state, '', href);
  });
  const { placeNow } = placesOf(history, false);
  const routeTree = createRootRoute({ component: () => <p>Drawn</p>, notFoundComponent: () => <p>Drawn</p> });
  const screen = await render(<RouterProvider router={createRouter({ routeTree, history })} />);
  await expect.element(screen.getByText('Drawn')).toBeVisible();
  return { history, placeNow };
}

const written = () => window.location.href.slice(window.location.origin.length);

test.for([
  '/harbour',
  '/harbour/',
  '/harbour/a%20ship/%7B7%7D',
  '/harbour/ships?q=a+b&n=01&wind=%22W%22&empty=#log',
  '/harbour#log/{a}/%7Bb%7D/%C3%A9%20/%2F',
])('the router leaves %s in the address bar as it was written', async (address, context) => {
  const { history, placeNow } = await opened(context, address);

  // The browser hears of a move a turn later.
  await new Promise((done) => requestAnimationFrame(done));
  expect(written()).toBe(address);
  expect(history.location.href).toBe(address);
  expect(placeNow()).toMatchObject({ href: address, move: 0, arrival: 'opened' });
});

test('each move has the next number, and says how the person came to where they are', () => {
  // One of the memory's, since Back in this page would leave the test.
  const history = createMemoryHistory({ initialEntries: ['/harbour'] });
  const { loadedAt, placeNow } = placesOf(history, true);
  const first = placeNow();
  expect(first).toEqual({ move: 0, href: '/harbour', note: {}, key: expect.any(String), index: 0, arrival: 'reloaded' });
  expect(loadedAt).toBe(0);

  history.push('/harbour/ships#%7B7%7D', { log: ['Rain'] });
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
