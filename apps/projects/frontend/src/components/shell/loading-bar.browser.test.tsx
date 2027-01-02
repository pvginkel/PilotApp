/**
 * The loading bar, at the top of the page, while the router
 * waits for what the next screen reads: once the wait has lasted 200 ms a thin line across the page, over
 * the screen left, until the next one comes; a shorter wait shows none. Its stretch keeps moving under
 * reduced motion. Where a switch waits, and for what, is screen-switch.spec.ts's.
 */

import { createMemoryHistory, createRootRoute, createRoute, createRouter, Outlet, RouterProvider } from '@tanstack/react-router';
import { beforeEach, describe, expect, test } from 'vitest';
import { page } from 'vitest/browser';
import { LoadingBar } from '@/components/shell/loading-bar';
import { PhoneBody } from '@/components/shell/phone-frame';
import { boxOf } from 'pilot-ui/testing/boxes';
import { advance, stopClock } from 'pilot-ui/testing/clock';
import { held } from 'pilot-ui/testing/held';
import { mount } from '@/testing/mount';

type Read = ReturnType<typeof held>;

/** The frame off a phone (desk-frame.tsx) over the screen of a place. */
const Desk = () => (
  <div className="screen-stack h-window">
    <div className="app">
      <LoadingBar />
      <main className="centre">
        <Outlet />
      </main>
    </div>
  </div>
);

/** The frame on a phone. */
const Phone = () => (
  <div className="screen-stack h-window">
    <PhoneBody away={false} inView>
      <Outlet />
    </PhoneBody>
  </div>
);

/** The frame over a screen for each place, all but the first of which wait as they open for a read of `reads`. */
function newRouter(reads: Read[], component: typeof Desk) {
  const root = createRootRoute({ component });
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
async function atTheLake(frame = Desk) {
  const reads: Read[] = [];
  const router = newRouter(reads, frame);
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
    stopClock();
  });

  test('shows once a wait has lasted 200 ms, across the page’s top, over the screen left, until the next one comes', async () => {
    const { bar, shown, to } = await atTheLake();
    const read = await to('woods');
    await advance(199);
    expect(bar.query()).toBeNull();
    await advance(1);
    expect(bar.query()).not.toBeNull();
    expect(shown()).toBe('lake');
    expect(boxOf(bar)).toMatchObject({ x: 0, y: 0, width: 1280, height: 3 });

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

  test('lies at the page’s top on a phone, across it, over the screen left', async () => {
    await page.viewport(390, 844);
    const { bar, shown, to } = await atTheLake(Phone);
    await to('woods');
    await advance(200);
    expect(shown()).toBe('lake');
    const line = boxOf(bar);
    expect(line).toMatchObject({ x: 0, y: 0, width: 390 });
    // 3 px of the page's at a phone's zoom, 107 %.
    expect(line.height).toBeCloseTo((3 * 32) / 30, 1);
  });

  test('keeps its stretch moving under reduced motion', async () => {
    const { bar, to } = await atTheLake();
    await to('woods');
    await advance(200);
    const line = bar.element();
    expect(getComputedStyle(line, '::before').animationDuration).toBe('1.2s');
    expect(line.getAnimations({ subtree: true }).map((animation) => animation.playState)).toEqual(['running']);
  });
});
