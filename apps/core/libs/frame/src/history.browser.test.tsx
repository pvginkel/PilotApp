/**
 * A router on the history of a frame, drawn on a page. The shell's end is functions of the test's own, which never
 * answer.
 */

import { createRootRoute, createRoute, createRouter, Link, Outlet, RouterProvider, useLocation } from '@tanstack/react-router';
import { expect, test } from 'vitest';
import { page } from 'vitest/browser';
import { render } from 'vitest-browser-react';
import { place } from '../tests/place';
import { frameHistory } from './history';
import type { Move, Place, Step } from './words';

declare module '@tanstack/react-router' {
  interface HistoryState {
    deck?: number;
  }
}

function Frame() {
  const { href, state } = useLocation();
  return (
    <>
      <output>{`${href} on deck ${state.deck ?? 0}`}</output>
      <Outlet />
    </>
  );
}

const root = createRootRoute({ component: Frame });
const ships = createRoute({
  getParentRoute: () => root,
  path: '/harbour/ships',
  component: () => (
    <Link to="/harbour/ships/$ship" params={{ ship: '7' }} hash="mast" state={{ deck: 2 }}>
      The seventh
    </Link>
  ),
});
const ship = createRoute({ getParentRoute: () => root, path: '/harbour/ships/$ship', component: () => <h1>Ship {ship.useParams().ship}</h1> });
const routeTree = root.addChildren([ships, ship]);

/** An app at a place, with what the shell is told. */
async function mounted(over: Partial<Place> = {}) {
  const told: (Move | Step)[] = [];
  const tell = (said: Move | Step) => {
    told.push(said);
    return new Promise<never>(() => {});
  };
  const { history, take } = frameHistory({ move: tell, go: tell }, place(over));
  const router = createRouter({ routeTree, history });
  await render(<RouterProvider router={router} />);
  return { history, take, told };
}

/** What the browser has of this page. */
const browsers = () => ({ href: window.location.href, length: window.history.length, state: window.history.state as unknown });

test('The router opens at the place that it was told, and tells the shell of nothing', async () => {
  const { told } = await mounted({ href: '/harbour/ships/7#mast', note: { deck: 3 } });

  await expect.element(page.getByRole('heading')).toHaveTextContent('Ship 7');
  await expect.element(page.getByRole('status')).toHaveTextContent('/harbour/ships/7#mast on deck 3');
  expect(told).toEqual([]);
});

test('A link has the shell’s address, and a press on it moves the router alone, with nobody answering', async () => {
  const before = browsers();
  const { history, told } = await mounted();
  const link = page.getByRole('link', { name: 'The seventh' });
  await expect.element(link).toHaveAttribute('href', '/harbour/ships/7#mast');

  await link.click();

  await expect.element(page.getByRole('heading')).toHaveTextContent('Ship 7');
  await expect.element(page.getByRole('status')).toHaveTextContent('/harbour/ships/7#mast on deck 2');
  expect(told).toEqual([
    { known: 4, adds: true, href: '/harbour/ships/7#mast', note: expect.objectContaining({ deck: 2 }), key: history.location.state.__TSR_key },
  ]);
  expect(browsers()).toEqual(before);
  expect(history.length).toBe(window.history.length);
});

test('The router goes where the shell tells it, with the note of the entry', async () => {
  const { take } = await mounted();
  await expect.element(page.getByRole('link')).toBeVisible();

  take(place({ move: 5, href: '/harbour/ships/9', key: 'nine', note: { deck: 4 }, index: 6, arrival: 'returned' }));

  await expect.element(page.getByRole('heading')).toHaveTextContent('Ship 9');
  await expect.element(page.getByRole('status')).toHaveTextContent('/harbour/ships/9 on deck 4');
});
