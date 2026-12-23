/**
 * The app's one question for every act that asks first (F67.1; ui-conventions.md, "One question
 * for every act that asks first"), shown on its first user, a running work item's Stop
 * (stop-resume.spec.ts has its act, its words and its keys): a popover under the button, centred on
 * it and 9px off it, a triangle on its edge pointing at the button's middle, kept 8px inside the
 * window and over the button where the room under it is short, moving with the button as the
 * window is resized; white in the light theme and a step lighter than the page in the dark; the
 * button keeping its hover's look while it asks. While it stands a clear layer lies over the page
 * under it: a press there drops the question, the focus back on its button, and reaches nothing
 * else, the page does not scroll under the wheel, nothing under the pointer shows its hover, and a
 * swipe on it scrolls nothing; its button leaving the sight drops it, moving no focus. On a phone
 * a tap outside it only dismisses it.
 */

import type { Locator } from '@playwright/test';
import { cssColour } from '../support/contrast';
import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';
import type { People } from '../support/people';
import type { Projects } from '../support/projects';
import { PHONE_ZOOM, setDesktopViewport } from '../support/screen';
import { heardClicks } from '../support/steps';

interface Fixtures {
  people: People;
  projects: Projects;
}

/**
 * A project with `count` work items under way, signed in as its member: the project and the items,
 * the newest last, the first running and each other running or held by the gate; each offers Stop.
 */
async function running({ people, projects }: Fixtures, count = 1) {
  const me = await people.signIn();
  const project = await projects.make({ name: makeUnique('Ask'), members: [me.handle!] });
  const works: string[] = [];
  for (let n = 1; n <= count; n += 1) {
    const work = await projects.startWork(project, { title: `Surveying sheet ${n}`, brief: 'Survey the stylesheets.', cwd: '/work/Example' });
    await expect.poll(async () => (await projects.work(project, work)).state).toMatch(n === 1 ? /^running$/ : /^(running|held)$/);
    works.push(work);
  }
  return { project, works };
}

interface Placed {
  /** The popover's box, and its button's. */
  pop: { left: number; right: number; top: number; bottom: number; middle: number };
  button: { top: number; bottom: number; middle: number };
  /** The middle of the pointer along the popover's edge, and whether it stands on its foot. */
  pointer: number;
  above: boolean;
  /** The window's inner width. */
  width: number;
}

/** Where the question stands against its button, in the window's pixels. */
async function placed(pop: Locator, button: Locator): Promise<Placed> {
  const anchor = await button.evaluate((element) => {
    const box = element.getBoundingClientRect();
    return { top: box.top, bottom: box.bottom, middle: box.left + box.width / 2 };
  });
  return pop.evaluate((element, button) => {
    const box = element.getBoundingClientRect();
    const tip = getComputedStyle(element, '::before');
    // The pointer's place in the popover is the page's, which the page's zoom takes to the window's.
    const zoom = Number(getComputedStyle(document.documentElement).getPropertyValue('--zoom'));
    return {
      pop: { left: box.left, right: box.right, top: box.top, bottom: box.bottom, middle: box.left + box.width / 2 },
      button,
      pointer: box.left + (element.clientLeft + parseFloat(tip.left) + parseFloat(tip.width) / 2) * zoom,
      above: element.classList.contains('above'),
      width: document.documentElement.clientWidth,
    };
  }, anchor);
}

/** An element's middle, in the window's pixels. */
async function middleOf(locator: Locator): Promise<{ x: number; y: number }> {
  const box = (await locator.boundingBox())!;
  return { x: box.x + box.width / 2, y: box.y + box.height / 2 };
}

/** A computed style of an element. */
const styleOf = (locator: Locator, property: string) =>
  locator.evaluate((element, property) => getComputedStyle(element).getPropertyValue(property), property);

test.describe('The one question', () => {
  test('opens under its button, centred on it and 9px off it, its pointer at the button’s middle; the button keeps its hover’s look while it asks; a resize moves it with the button', { tag: '@core' }, async ({
    people,
    projects,
    timeline,
    page,
  }) => {
    const { project, works } = await running({ people, projects });
    await timeline.open(project);
    const item = timeline.item(works[0]).work;
    const rest = await styleOf(item.stop, 'background-color');

    await item.stop.click();
    await expect(item.stopAsk.root).toBeVisible();
    await expect(item.stopAsk.root).toHaveAttribute('role', 'dialog');
    await expect(item.stop).toHaveAttribute('aria-haspopup', 'dialog');
    let at = await placed(item.stopAsk.root, item.stop);
    expect(at.above).toBe(false);
    expect(at.pop.top - at.button.bottom).toBeCloseTo(9, 0);
    expect(at.pop.middle).toBeCloseTo(at.button.middle, 0);
    expect(at.pointer).toBeCloseTo(at.button.middle, 0);
    // The mouse is on the layer now, not on the button, which keeps the accent all the same.
    await expect(item.stop).toHaveCSS('background-color', await cssColour(page, 'hsl(var(--accent))'));
    expect(rest).not.toBe(await cssColour(page, 'hsl(var(--accent))'));

    const size = page.viewportSize()!;
    await page.setViewportSize({ width: size.width - 240, height: size.height });
    await expect.poll(async () => (await placed(item.stopAsk.root, item.stop)).pop.middle - (await middleOf(item.stop)).x).toBeCloseTo(0, 0);
    at = await placed(item.stopAsk.root, item.stop);
    expect(at.pop.top - at.button.bottom).toBeCloseTo(9, 0);
    expect(at.pointer).toBeCloseTo(at.button.middle, 0);

    await item.stopAsk.cancel.click();
    await expect(item.stop).toHaveCSS('background-color', rest);
  });

  test('stands over its button where the room under it is short, its pointer on its foot', async ({ people, projects, timeline, page }) => {
    // A stopped item's Close at the foot of a timeline that runs past the window.
    await setDesktopViewport(page, { width: 1280, height: 420 });
    const { project, works } = await running({ people, projects });
    await projects.stop(works[0]);
    await timeline.open(project);
    const item = timeline.item(works[0]).work;
    await expect(item.close).toBeInViewport({ ratio: 1 });

    await item.close.click();
    const at = await placed(item.closeAsk.root, item.close);
    expect(at.above).toBe(true);
    expect(at.button.top - at.pop.bottom).toBeCloseTo(9, 0);
    expect(at.pop.middle).toBeCloseTo(at.button.middle, 0);
    expect(at.pointer).toBeCloseTo(at.button.middle, 0);
    expect(await item.closeAsk.root.evaluate((element) => getComputedStyle(element, '::before').bottom)).toBe('-6px');
  });

  test('takes a press outside it alone: a link or a button under it does nothing, the click reaches nothing, and the question drops, the focus back on its button', async ({
    people,
    projects,
    timeline,
    projectHead,
    page,
  }) => {
    const { project, works } = await running({ people, projects });
    await timeline.open(project);
    const item = timeline.item(works[0]).work;
    const address = page.url();

    const clicks = await heardClicks(page);
    // The session log's link beside Stop, the project's menu in the head, and the page's empty foot.
    for (const press of [
      () => item.sessionLog.click({ force: true }),
      () => projectHead.menuButton.click({ force: true }),
      () => page.mouse.click(2, page.viewportSize()!.height - 2),
    ]) {
      await item.stop.click();
      await expect(item.stopAsk.root).toBeVisible();
      const heard = await clicks();
      await press();
      await expect(item.stopAsk.root).toHaveCount(0);
      await expect(item.stop).toBeFocused();
      expect(await clicks()).toBe(heard);
      expect(page.url()).toBe(address);
      await expect(projectHead.menu).toHaveCount(0);
    }
    expect((await projects.work(project, works[0])).state).toBe('running');
  });

  test('holds the page still while it stands: the wheel scrolls nothing, nothing under the pointer shows its hover, and a swipe on the layer would scroll nothing', async ({
    people,
    projects,
    timeline,
    page,
  }) => {
    await setDesktopViewport(page, { width: 1280, height: 520 });
    const { project, works } = await running({ people, projects }, 4);
    await timeline.open(project);
    const item = timeline.item(works[3]).work;
    await expect(item.stop).toBeInViewport({ ratio: 1 });
    const before = await timeline.scrollTop();
    expect(before).toBeGreaterThan(0);

    await item.stop.click();
    await expect(item.stopAsk.layer).toHaveCSS('touch-action', 'none');
    const feed = await middleOf(timeline.root);
    await page.mouse.move(feed.x, feed.y);
    await page.mouse.wheel(0, -400);
    await expect(item.stopAsk.root).toBeVisible();
    expect(await timeline.scrollTop()).toBe(before);

    // Session log's link at rest: muted; under the pointer, with no question, its hover's colour.
    const log = timeline.item(works[2]).work.sessionLog;
    const muted = await styleOf(log, 'color');
    const there = await middleOf(log);
    await page.mouse.move(there.x, there.y);
    await expect(log).toHaveCSS('color', muted);

    await item.stopAsk.cancel.click();
    await page.mouse.move(there.x, there.y + 1);
    await expect(log).not.toHaveCSS('color', muted);
    await page.mouse.move(feed.x, feed.y);
    await page.mouse.wheel(0, -400);
    await expect.poll(() => timeline.scrollTop()).toBeLessThan(before);
  });

  test('drops when its button leaves the sight, moving no focus', async ({ people, projects, timeline, page }) => {
    await setDesktopViewport(page, { width: 1280, height: 520 });
    const { project, works } = await running({ people, projects }, 4);
    await timeline.open(project);
    const item = timeline.item(works[3]).work;
    await expect(item.stop).toBeInViewport({ ratio: 1 });

    await item.stop.click();
    await expect(item.stopAsk.cancel).toBeFocused();
    await timeline.scrollToTop();
    await expect(item.stopAsk.root).toHaveCount(0);
    await expect(item.stop).not.toBeFocused();
  });

  test('is white in the light theme and a step lighter than the page in the dark, its pointer in its colour', async ({
    people,
    projects,
    timeline,
    page,
  }) => {
    const { project, works } = await running({ people, projects });
    await timeline.open(project);
    const item = timeline.item(works[0]).work;
    await item.stop.click();
    for (const [scheme, colour] of [
      ['light', 'rgb(255, 255, 255)'],
      ['dark', await cssColour(page, 'hsl(217 32% 12%)')],
    ] as const) {
      await page.emulateMedia({ colorScheme: scheme });
      await expect(page.locator('html')).toHaveAttribute('data-theme', scheme);
      await expect(item.stopAsk.root).toHaveCSS('background-color', colour);
      expect(await item.stopAsk.root.evaluate((element) => getComputedStyle(element, '::before').backgroundColor)).toBe(colour);
    }
  });
});

test.describe('The one question on a phone', () => {
  // Held sideways, where Stop is its head's last icon; upright, the link icon and Discuss stand
  // right of it, and its question has room inside the window.
  test.use({ viewport: { width: 844, height: 390 }, hasTouch: true });

  test('is kept 8px inside the window, its pointer at its button’s middle; a tap outside it only dismisses it', async ({
    people,
    projects,
    timeline,
    page,
  }) => {
    const { project, works } = await running({ people, projects });
    await timeline.open(project);
    const item = timeline.item(works[0]).work;
    const address = page.url();

    await item.stop.tap();
    await expect(item.stopAsk.cancel).toBeFocused();
    const at = await placed(item.stopAsk.root, item.stop);
    expect(at.width - at.pop.right).toBeCloseTo(8 * PHONE_ZOOM, 0);
    expect(at.pointer).toBeCloseTo(at.button.middle, 0);

    // The session log's link under the layer.
    const clicks = await heardClicks(page);
    const log = await middleOf(item.sessionLog);
    await page.touchscreen.tap(log.x, log.y);
    await expect(item.stopAsk.root).toHaveCount(0);
    await expect(item.stop).toBeFocused();
    expect(page.url()).toBe(address);
    expect(await clicks()).toBe(0);
    expect((await projects.work(project, works[0])).state).toBe('running');
  });
});
