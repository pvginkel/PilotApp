/**
 * A page's beat (use-app-page.ts; F147; DB 312): none before its person's first input and before
 * their handle, then at once, every thirty seconds while they are active and at once when what the
 * page shows changes, naming the project it shows, none at an address of none (F147), and none while
 * the dashboard or Chat shows (F160.5, F175.3); after two minutes without input its away. By each of
 * its beats the page is in use, and by nothing else.
 */

import { expect, test, vi } from 'vitest';
import { useBeat } from '@/hooks/use-app-page';
import type { Self } from '@/hooks/use-self';
import { advance, stopClock } from 'pilot-ui/testing/clock';
import { mount } from '@/testing/mount';
import { newcomer, person } from '@/testing/people';

interface Shown {
  self?: Self;
  /** The project at the page's address. */
  at?: string | null;
  /** Whether the Projects screen shows, and not the dashboard or Chat before it. */
  projects?: boolean;
}

/** A page in front of its person, every send of it in `sent`, in order: each first beat is answered with an id of its own. */
async function page(first: Shown) {
  const sent: unknown[][] = [];
  let opened = 0;
  const inUse = vi.fn();
  const sends = {
    inUse,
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
  function Page({ self = person(), at = 'camping', projects = true }: Shown) {
    useBeat(self, at, projects, sends);
    return null;
  }
  const screen = await mount(<Page {...first} />);
  return {
    /** What it sent since the last look. */
    sent: () => sent.splice(0),
    /** How often it was in use. */
    used: () => inUse.mock.calls.length,
    shows: (next: Shown) => screen.rerender(<Page {...next} />),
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

test('it beats nothing at the handle step', async () => {
  stopClock(undefined, { performance: true });
  const { sent } = await page({ self: newcomer() });
  await input();
  await advance(31_000);
  expect(sent()).toEqual([]);
});

test('it is in use at each of its beats, and at no moment between them or once it sent its away', async () => {
  stopClock(undefined, { performance: true });
  const { used } = await page({});
  await advance(31_000);
  expect(used()).toBe(0);

  await input();
  expect(used()).toBe(1);
  await input();
  await advance(29_999);
  expect(used()).toBe(1);
  await advance(1);
  expect(used()).toBe(2);

  await advance(600_000);
  const last = used();
  await advance(3_600_000);
  expect(used()).toBe(last);
});
