/**
 * The lists' one width off a phone (F175.7): Chat's divider at its list's right edge and the project
 * list's at the side column's, one piece, a drag line whose rule turns the primary while it is
 * pointed at, dragged or focused, which, dragged or moved 16 px a press by ← and → while it has the
 * focus, sets the width in pixels from 240 px to half the window, 300 px until set; one width for
 * the project list and Chat's, kept in the browser, the project list standing at it beside the
 * centre and in the narrow width's drawer, which has no divider; a width held in for want of room
 * kept as it was; no divider on a phone.
 */

import type { Locator, Page } from '@playwright/test';
import { cssColour } from '../support/contrast';
import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';

/** The colour of the divider's rule, its `::after`. */
const rule = (divider: Locator) => divider.evaluate((line) => getComputedStyle(line, '::after').backgroundColor);

/** The lists' width the page holds, `--tabs`. */
const pageWidth = (page: Page) => page.evaluate(() => getComputedStyle(document.documentElement).getPropertyValue('--tabs'));

test.describe('The lists’ width', () => {
  test.use({ viewport: { width: 1600, height: 800 } });

  test('Chat’s divider, at its list’s right edge, its rule the primary while pointed at, dragged or focused, sets the one width from 300 px, which the project list takes beside the centre and in the narrow width’s drawer, and a reload keeps', async ({
    page,
    people,
    chatScreen,
    shell,
  }) => {
    await people.signIn();
    await chatScreen.open();
    const list = chatScreen.list;
    const divider = list.divider;
    const primary = await cssColour(page, 'hsl(var(--primary))');

    // 300 px until set, from 240 px to half the window.
    await expect(divider).toHaveAttribute('role', 'separator');
    await expect(divider).toHaveAccessibleName('The list’s width');
    await expect(divider).toHaveAttribute('aria-valuenow', '300');
    await expect(divider).toHaveAttribute('aria-valuemin', '240');
    await expect(divider).toHaveAttribute('aria-valuemax', '800');
    expect(await list.width()).toBe(300);
    expect(await pageWidth(page)).toBe('300px');

    // Over the list's rule, taking no room: its own rule on the list's edge.
    const [pane, line, column] = await Promise.all([list.root, divider, chatScreen.conversation].map(async (each) => (await each.boundingBox())!));
    expect(line.x).toBe(pane.x + pane.width - 3);
    expect(line.width).toBe(8);
    expect(column.x).toBe(pane.x + pane.width);

    // Its rule the primary under the pointer, while dragged and while it has the focus; none at rest.
    const rest = await rule(divider);
    expect(rest).not.toBe(primary);
    await divider.hover();
    expect(await rule(divider)).toBe(primary);
    await page.mouse.move(800, 400);
    expect(await rule(divider)).toBe(rest);

    // Dragged, the list follows as it goes, and keeps the width where it is let go.
    await list.drag(60, false);
    await expect(divider).toHaveAttribute('data-dragging', '');
    expect(await rule(divider)).toBe(primary);
    await expect.poll(() => list.width()).toBe(360);
    await page.mouse.up();
    await expect(divider).not.toHaveAttribute('data-dragging');
    await expect(divider).toHaveAttribute('aria-valuenow', '360');
    expect(await list.width()).toBe(360);
    expect((await chatScreen.conversation.boundingBox())!.x).toBe(360);
    expect(await pageWidth(page)).toBe('360px');

    await divider.focus();
    await page.keyboard.press('ArrowRight');
    await page.keyboard.press('ArrowLeft');
    await page.mouse.move(800, 400);
    await expect(divider).toBeFocused();
    expect(await rule(divider)).toBe(primary);

    // One width for both: the project list stands at it beside the centre.
    await shell.projectsTab.click();
    await expect(shell.side).toBeVisible();
    expect((await shell.side.boundingBox())!.width).toBe(360);
    expect((await shell.centre.boundingBox())!.x).toBe(360);

    // Kept in the browser: a reload finds it, and the narrow width's drawer opens at it.
    await page.setViewportSize({ width: 1100, height: 800 });
    await page.reload();
    await expect(shell.drawerToggle).toBeVisible();
    await shell.drawerToggle.click();
    await expect.poll(async () => (await shell.side.boundingBox())?.x).toBe(0);
    expect((await shell.side.boundingBox())!.width).toBe(360);

    await page.setViewportSize({ width: 1600, height: 800 });
    await chatScreen.open();
    await expect(divider).toHaveAttribute('aria-valuenow', '360');
    expect(await list.width()).toBe(360);
  });

  test('the project list’s divider, over the side column’s right edge, its rule the primary while pointed at, dragged or focused, sets the one width from 240 px to half the window, which Chat’s list takes; the narrow width’s drawer has none and opens at it, and a phone none', async ({
    page,
    people,
    projects,
    projectList,
    chatScreen,
    shell,
  }) => {
    const me = await people.signIn();
    const id = await projects.make({ name: makeUnique('Wide'), members: [me.handle!] });
    await projectList.open(id);
    const divider = projectList.divider;
    const primary = await cssColour(page, 'hsl(var(--primary))');
    const side = async () => (await shell.side.boundingBox())!;

    await expect(divider).toHaveAttribute('role', 'separator');
    await expect(divider).toHaveAccessibleName('The list’s width');
    await expect(divider).toHaveAttribute('aria-valuenow', '300');
    await expect(divider).toHaveAttribute('aria-valuemin', '240');
    await expect(divider).toHaveAttribute('aria-valuemax', '800');

    // Over the side column's rule, taking no room: its own rule on the column's edge.
    const [column, line, centre] = await Promise.all([shell.side, divider, shell.centre].map(async (each) => (await each.boundingBox())!));
    expect(column.width).toBe(300);
    expect(line.x).toBe(column.x + column.width - 3);
    expect(line.width).toBe(8);
    expect(line.height).toBe(column.height);
    expect(centre.x).toBe(column.x + column.width);

    const rest = await rule(divider);
    expect(rest).not.toBe(primary);
    await divider.hover();
    expect(await rule(divider)).toBe(primary);
    await page.mouse.move(800, 400);
    expect(await rule(divider)).toBe(rest);

    // Dragged, the column and the centre follow as it goes, and the width is kept where it is let go.
    await projectList.drag(60, false);
    await expect(divider).toHaveAttribute('data-dragging', '');
    expect(await rule(divider)).toBe(primary);
    await expect.poll(async () => (await side()).width).toBe(360);
    expect((await shell.centre.boundingBox())!.x).toBe(360);
    await page.mouse.up();
    await expect(divider).not.toHaveAttribute('data-dragging');
    await expect(divider).toHaveAttribute('aria-valuenow', '360');
    expect(await pageWidth(page)).toBe('360px');
    expect((await side()).width).toBe(360);

    // 16 px a press, from 240 px to half the window.
    await divider.focus();
    await page.keyboard.press('ArrowRight');
    await expect(divider).toHaveAttribute('aria-valuenow', '376');
    await page.keyboard.press('ArrowLeft');
    await page.keyboard.press('ArrowLeft');
    await expect(divider).toHaveAttribute('aria-valuenow', '344');
    expect(await rule(divider)).toBe(primary);
    await projectList.drag(-200);
    await expect(divider).toHaveAttribute('aria-valuenow', '240');
    expect((await side()).width).toBe(240);
    await projectList.drag(700);
    await expect(divider).toHaveAttribute('aria-valuenow', '800');
    expect((await side()).width).toBe(800);
    await projectList.drag(-440);
    await expect(divider).toHaveAttribute('aria-valuenow', '360');

    // One width for both: Chat's list stands at it, its divider telling it.
    await chatScreen.open();
    await expect(chatScreen.list.divider).toHaveAttribute('aria-valuenow', '360');
    expect(await chatScreen.list.width()).toBe(360);
    await shell.projectsTab.click();

    // The narrow width's drawer has no divider, and opens at the width kept.
    await page.setViewportSize({ width: 1100, height: 800 });
    await expect(shell.drawerToggle).toBeVisible();
    await expect(divider).toHaveCount(0);
    await shell.drawerToggle.click();
    await expect.poll(async () => (await shell.side.boundingBox())?.x).toBe(0);
    expect((await side()).width).toBe(360);
    await expect(divider).toHaveCount(0);

    // A phone has no side column.
    await page.setViewportSize({ width: 400, height: 800 });
    await expect(shell.side).toHaveCount(0);
    await expect(divider).toHaveCount(0);
  });

  test('stands from 240 px to half the window at every width off a phone, a width held in for want of room kept as it was; the arrow keys move it 16 px a press; a phone has no divider', async ({
    page,
    people,
    chatScreen,
  }) => {
    await people.signIn();
    await page.setViewportSize({ width: 1200, height: 800 });
    await chatScreen.open();
    const list = chatScreen.list;
    const divider = list.divider;

    await list.drag(-200);
    await expect(divider).toHaveAttribute('aria-valuenow', '240');
    expect(await list.width()).toBe(240);
    await list.drag(700);
    await expect(divider).toHaveAttribute('aria-valuenow', '600');
    await expect(divider).toHaveAttribute('aria-valuemax', '600');
    expect(await list.width()).toBe(600);

    // Held in to half a narrower window, and kept as it was; a press that moves nothing keeps nothing.
    await page.setViewportSize({ width: 1000, height: 800 });
    await expect(divider).toHaveAttribute('aria-valuenow', '500');
    await expect(divider).toHaveAttribute('aria-valuemax', '500');
    expect(await list.width()).toBe(500);
    await list.drag(0);
    await page.setViewportSize({ width: 1300, height: 800 });
    await expect(divider).toHaveAttribute('aria-valuenow', '600');
    expect(await list.width()).toBe(600);

    await divider.focus();
    await page.keyboard.press('ArrowRight');
    await expect(divider).toHaveAttribute('aria-valuenow', '616');
    await page.keyboard.press('ArrowLeft');
    await page.keyboard.press('ArrowLeft');
    await expect(divider).toHaveAttribute('aria-valuenow', '584');
    expect(await list.width()).toBe(584);
    await page.reload();
    await expect(divider).toHaveAttribute('aria-valuenow', '584');

    await page.setViewportSize({ width: 400, height: 800 });
    await expect(chatScreen.root).toBeVisible();
    await expect(divider).toHaveCount(0);
  });
});
