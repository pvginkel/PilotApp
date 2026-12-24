/**
 * The loading bar, in the frame's box under the top bar, while the router waits for what the next
 * screen reads: once the wait has lasted 200 ms a thin line across the page, over the screen left,
 * until the next one comes; a shorter wait shows none. Where a switch waits, and for what, is
 * screen-switch.spec.ts's.
 */

import { createMemoryHistory, createRootRoute, createRoute, createRouter, Outlet, RouterProvider } from '@tanstack/react-router';
import { afterEach, beforeEach, describe, expect, test, vi } from 'vitest';
import { LoadingBar } from '@/components/shell/loading-bar';
import { boxOf } from '@/testing/boxes';
import { advance } from '@/testing/clock';
import { held } from '@/testing/held';
import { mount } from '@/testing/mount';

type Read = ReturnType<typeof held>;

/** The frame off a phone (desk-frame.tsx) over a screen for each place, all but the first of which wait as they open for a read of `reads`. */
function newRouter(reads: Read[]) {
  const root = createRootRoute({
    component: () => (
      <div className="screen-stack h-window">
        <header className="topbar" data-testid="topbar" />
        <div className="app">
          <LoadingBar />
          <main className="centre">
            <Outlet />
          </main>
        </div>
      </div>
    ),
  });
  const places = ['lake', 'woods', 'hills'].map((place) =>
    createRoute({
      getParentRoute: () => root,
      path: place,
      loader: () => {
        if (place === 'lake') return undefined;
        const read = held();
        reads.push(read);
        return read.promise;
      },
      component: () => <h1>{place}</h1>,
    }),
  );
  return createRouter({ routeTree: root.addChildren(places), history: createMemoryHistory({ initialEntries: ['/lake'] }) });
}

/** The first screen, with the switch to another place on its way once `to` is called. */
async function atTheLake() {
  const reads: Read[] = [];
  const router = newRouter(reads);
  // The type registered is the app's own router's (App.tsx).
  const screen = await mount(<RouterProvider router={router as never} />);
  await advance(0);
  const bar = screen.getByRole('progressbar', { name: 'Loading' });
  const shown = () => screen.getByRole('heading').element().textContent;
  expect(shown()).toBe('lake');
  expect(bar.query()).toBeNull();
  return {
    screen,
    bar,
    shown,
    to: async (place: string) => {
      void router.navigate({ to: `/${place}` as never });
      await advance(0);
      return reads.at(-1)!;
    },
  };
}

describe('The loading bar', () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  test('shows once a wait has lasted 200 ms, under the top bar, across the page, over the screen left, until the next one comes', async () => {
    const { screen, bar, shown, to } = await atTheLake();
    const read = await to('woods');
    await advance(199);
    expect(bar.query()).toBeNull();
    await advance(1);
    expect(bar.query()).not.toBeNull();
    expect(shown()).toBe('lake');
    const [line, top] = [boxOf(bar), boxOf(screen.getByTestId('topbar'))];
    expect([line.x, line.width, line.height]).toEqual([0, 1280, 3]);
    expect(line.y).toBeCloseTo(top.bottom, 0);

    read.resolve();
    await advance(0);
    expect(shown()).toBe('woods');
    expect(bar.query()).toBeNull();
  });

  test('shows nothing for a shorter wait, nor sooner for the wait after it', async () => {
    const { bar, shown, to } = await atTheLake();
    const read = await to('woods');
    await advance(199);
    read.resolve();
    await advance(0);
    expect(shown()).toBe('woods');
    await advance(400);
    expect(bar.query()).toBeNull();

    await to('hills');
    await advance(199);
    expect(bar.query()).toBeNull();
    await advance(1);
    expect(bar.query()).not.toBeNull();
    expect(shown()).toBe('woods');
  });
});
