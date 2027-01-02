/**
 * A page's beat (use-app-page.ts; F147; DB 312): none before its person's first input, then at once,
 * every thirty seconds while they are active and at once when what the page shows changes, naming the
 * project it shows, none at an address of none (F147), and none while the dashboard or Chat shows
 * (F160.5, F175.3); after two minutes without input its away, and at once as it goes out of view. What
 * is in view is src/lib/page-in-view.browser.test.ts's.
 */

import { told } from 'pilot-core-frame';
import { expect, test, vi } from 'vitest';
import { useBeat } from '@/hooks/use-app-page';
import { advance, stopClock } from 'pilot-ui/testing/clock';
import { mount } from '@/testing/mount';

interface Shown {
  /** The project at the page's address. */
  at?: string | null;
  /** Whether the Projects screen shows, and not the dashboard or Chat before it. */
  projects?: boolean;
}

/** A page in front of its person, every send of it in `sent`, in order: each first beat is answered with an id of its own. */
async function page(first: Shown) {
  const sent: unknown[][] = [];
  let opened = 0;
  const sends = {
    open: vi.fn(async (project: string | null) => {
      sent.push(['open', project]);
      return `page-${++opened}`;
    }),
    beat: vi.fn(async (id: string, project: string | null) => {
      sent.push(['beat', id, project]);
      return true;
    }),
    away: vi.fn((id: string) => void sent.push(['away', id])),
  };
  const { tell: inView, ...page } = told(true);
  function Page({ at = 'camping', projects = true }: Shown) {
    useBeat(at, projects, page, sends);
    return null;
  }
  const screen = await mount(<Page {...first} />);
  return {
    /** What it sent since the last look. */
    sent: () => sent.splice(0),
    shows: (next: Shown) => screen.rerender(<Page {...next} />),
    /** The page goes out of view, or comes back into it. */
    inView,
  };
}

/** The person's input: their pointer moves over the page. */
async function input(): Promise<void> {
  window.dispatchEvent(new PointerEvent('pointermove'));
  await advance(0);
}

test('it beats nothing until its person is active in it, then at once, with the project it shows', async () => {
  stopClock(undefined, { performance: true });
  const { sent } = await page({ at: 'camping' });
  await advance(31_000);
  expect(sent()).toEqual([]);

  await input();
  expect(sent()).toEqual([['open', 'camping']]);
});

test('it beats every thirty seconds while its person is active', async () => {
  stopClock(undefined, { performance: true });
  const { sent } = await page({ at: 'camping' });
  await input();
  sent();

  await advance(29_999);
  expect(sent()).toEqual([]);
  await advance(1);
  expect(sent()).toEqual([['beat', 'page-1', 'camping']]);
});

test('it shows no project while the dashboard or Chat shows, and the project at once as Projects shows it', async () => {
  stopClock(undefined, { performance: true });
  const { sent, shows } = await page({ at: 'camping', projects: false });
  await input();
  expect(sent()).toEqual([['open', null]]);

  await shows({ at: 'camping', projects: true });
  await advance(0);
  expect(sent()).toEqual([['beat', 'page-1', 'camping']]);

  await shows({ at: 'camping', projects: false });
  await advance(0);
  expect(sent()).toEqual([['beat', 'page-1', null]]);
});

test('it shows no project on a page of none', async () => {
  stopClock(undefined, { performance: true });
  const { sent } = await page({ at: null });
  await input();
  expect(sent()).toEqual([['open', null]]);
});

test('it sends its away after two minutes without input, and beats afresh at the next', async () => {
  stopClock(undefined, { performance: true });
  const { sent } = await page({ at: null });
  await input();
  sent();

  for (let beat = 0; beat < 3; beat++) {
    await advance(30_000);
    expect(sent()).toEqual([['beat', 'page-1', null]]);
  }
  await advance(29_999);
  expect(sent()).toEqual([]);
  await advance(1);
  expect(sent()).toContainEqual(['away', 'page-1']);

  await input();
  expect(sent()).toEqual([['open', null]]);
});

test('it sends its away at once as it goes out of view, beats nothing there, and beats afresh as it is back where its person was active in the last two minutes', async () => {
  stopClock(undefined, { performance: true });
  const { sent, shows, inView } = await page({ at: 'camping' });
  await input();
  sent();

  inView(false);
  expect(sent()).toEqual([['away', 'page-1']]);
  await input();
  await shows({ at: 'cycling' });
  await advance(60_000);
  expect(sent()).toEqual([]);

  inView(true);
  await advance(0);
  expect(sent()).toEqual([['open', 'cycling']]);

  inView(false);
  await advance(120_000);
  sent();
  inView(true);
  await advance(31_000);
  expect(sent()).toEqual([]);
});
