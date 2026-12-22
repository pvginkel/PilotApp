/**
 * A project's tile (F1.1, F1.4; the mockup's "The plan's donut on a project's tile" and "The project
 * list's tiles"): at the name line's end the count badge, then the plan's donut, 4 px apart, the
 * badge first, so that the donut keeps its place as the badge comes and goes; none on a draft or on
 * a plan with no steps; both sized off the name, 1.2 times it, the badge's digit 0.75 times it; the
 * status line a step smaller than the name. Every tile has them: in the side column, in the narrow
 * width's drawer and on the phone's home. The name's line and the grid are project-list.spec.ts's.
 */

import type { Locator } from '@playwright/test';
import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';
import { PHONE_ZOOM } from '../support/screen';

const step = (id: string, status: 'pending' | 'in_progress' | 'done') => ({ id, title: `Step ${id}`, status });
const STEPS = [step('a', 'done'), step('b', 'in_progress'), step('c', 'pending'), step('d', 'pending')];
const QUESTION = { kind: 'question', title: 'Which lake?', text: '```question id=Q1\n```\n' } as const;

/** A computed style of `locator`'s, in pixels. */
const px = (locator: Locator, property: 'fontSize' | 'lineHeight') =>
  locator.evaluate((element, name) => parseFloat(getComputedStyle(element)[name]), property);

/** Where the tile's badge and donut stand, in the window's pixels: their boxes, and the name's line. */
async function marks(tile: Locator) {
  const [name, badge, ring, box] = await Promise.all(
    [tile.getByTestId('projects.tab.name'), tile.getByTestId('projects.tab.badge'), tile.getByTestId('projects.tab.ring'), tile].map(
      async (each) => (await each.boundingBox())!,
    ),
  );
  return { name, badge, ring, box };
}

/** Whether `rect`'s middle stands on `line`, the name's. */
const onLine = (rect: { y: number; height: number }, line: { y: number; height: number }) =>
  rect.y + rect.height / 2 > line.y && rect.y + rect.height / 2 < line.y + line.height;

test.describe('A project’s tile', () => {
  test('at the name line’s end the badge, then the plan’s donut, 4 px apart, each 1.2 times the name’s size and the digit 0.75 times it, the donut keeping its place as the badge comes and goes; none on a draft or on a plan with no steps; the status line a step smaller', async ({
    people,
    projects,
    projectList,
  }) => {
    const me = await people.signIn();
    const member = { members: [me.handle!] };
    const waiting = makeUnique('Waiting');
    const waitingId = await projects.makeWithSession({ name: waiting, tasks: STEPS, ...member });
    await projects.place(waitingId, QUESTION);
    const quiet = makeUnique('Quiet');
    const quietId = await projects.make({ name: quiet, tasks: STEPS, ...member });
    const bare = makeUnique('Bare');
    await projects.make({ name: bare, ...member });
    const draft = makeUnique('Draft');
    await projects.make({ name: draft, state: 'draft', tasks: STEPS, ...member });
    await projectList.open(quietId);
    await expect(projectList.badge(waiting)).toHaveText('1');

    // The donut: the steps done, in progress and the rest, from twelve o'clock.
    const ring = projectList.tab(waiting).getByTestId('projects.tab.ring');
    expect(await ring.locator('circle').evaluateAll((circles) => circles.map((circle) => circle.getAttribute('class')))).toEqual(['done', 'now', 'rest']);
    await expect(ring).toHaveAttribute('aria-hidden', 'true');

    // The badge first, then the donut, 4 px apart, on the name's line at its end.
    const name = await px(projectList.tabName(waiting), 'fontSize');
    expect(name).toBe(16);
    const at = await marks(projectList.tab(waiting));
    expect(at.ring.x - (at.badge.x + at.badge.width)).toBeCloseTo(4, 0);
    expect(at.box.x + at.box.width - (at.ring.x + at.ring.width)).toBeCloseTo(16, 0);
    expect(onLine(at.badge, at.name) && onLine(at.ring, at.name)).toBe(true);
    // Sized off the name: the donut 1.2 times it square, the badge as high and at least as wide, its digit 0.75 times it.
    expect(at.ring.width).toBeCloseTo(name * 1.2, 1);
    expect(at.ring.height).toBeCloseTo(name * 1.2, 1);
    expect(at.badge.height).toBeCloseTo(name * 1.2, 1);
    expect(at.badge.width).toBeGreaterThanOrEqual(at.ring.width - 0.1);
    expect(await px(projectList.badge(waiting), 'fontSize')).toBeCloseTo(name * 0.75, 1);

    // With no badge the donut keeps its place.
    await expect(projectList.badge(quiet)).toHaveCount(0);
    const [alone, quietBox] = await Promise.all(
      [projectList.tab(quiet).getByTestId('projects.tab.ring'), projectList.tab(quiet)].map(async (each) => (await each.boundingBox())!),
    );
    expect(alone.x - quietBox.x).toBeCloseTo(at.ring.x - at.box.x, 1);

    // None on a plan with no steps, nor on a draft.
    for (const none of [bare, draft]) {
      await expect(projectList.tab(none)).toBeVisible();
      await expect(projectList.tab(none).getByTestId('projects.tab.ring')).toHaveCount(0);
      await expect(projectList.tab(none).getByTestId('projects.tab.marks')).toHaveCount(0);
    }

    // The status line a step smaller than the name, the type scale's --text-sm.
    const smaller = await projectList.tab(waiting).evaluate((tile) => getComputedStyle(tile).getPropertyValue('--text-sm'));
    expect(await px(projectList.tab(waiting).getByTestId('projects.tab.status'), 'fontSize')).toBe(parseFloat(smaller));
    expect(parseFloat(smaller)).toBeLessThan(name);
  });

  test('every tile has them: in the narrow width’s drawer, and on the phone’s home at its step', async ({ page, people, projects, projectList, shell }) => {
    const me = await people.signIn();
    const waiting = makeUnique('Waiting');
    const waitingId = await projects.makeWithSession({ name: waiting, tasks: STEPS, members: [me.handle!] });
    await projects.place(waitingId, QUESTION);
    await page.setViewportSize({ width: 1100, height: 800 });
    await projectList.open(waitingId);

    await shell.drawerToggle.click();
    await expect.poll(async () => (await shell.side.boundingBox())?.x).toBe(0);
    const drawn = await marks(projectList.tab(waiting, shell.side));
    expect(onLine(drawn.badge, drawn.name) && onLine(drawn.ring, drawn.name)).toBe(true);
    expect(drawn.ring.x - (drawn.badge.x + drawn.badge.width)).toBeCloseTo(4, 0);
    expect(drawn.ring.height).toBeCloseTo(16 * 1.2, 1);

    await page.setViewportSize({ width: 390, height: 844 });
    await shell.open('/');
    const row = projectList.tab(waiting, shell.homeList);
    await expect(row.getByTestId('projects.tab.badge')).toHaveText('1');
    const home = await marks(row);
    expect(onLine(home.badge, home.name) && onLine(home.ring, home.name)).toBe(true);
    expect(home.ring.x - (home.badge.x + home.badge.width)).toBeCloseTo(4 * PHONE_ZOOM, 0);
    expect(home.ring.height).toBeCloseTo(16 * 1.2 * PHONE_ZOOM, 1);
    expect(home.badge.height).toBeCloseTo(home.ring.height, 1);
  });
});
