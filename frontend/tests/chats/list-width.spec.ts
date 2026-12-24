/**
 * The lists' one width off a phone (F175.7): Chat's divider at its list's right edge and the project
 * list's at the side column's, one piece, a drag line whose rule turns the primary while it is
 * pointed at, dragged or focused, 300 px until set; one width for the project list and Chat's, kept in
 * the browser, the project list standing at it beside the centre and in the narrow width's drawer,
 * which has no divider; no divider on a phone. Its bounds, its arrow keys and a width held in for want
 * of room are list-divider.browser.test.tsx's.
 */

import type { Locator, Page } from '@playwright/test';
import { cssColour } from '../support/contrast';
import { test, expect } from '../support/fixtures';

/** The colour of the divider's rule, its `::after`. */
const rule = (divider: Locator) => divider.evaluate((line) => getComputedStyle(line, '::after').backgroundColor);

/** The lists' width the page holds, `--tabs`. */
const pageWidth = (page: Page) => page.evaluate(() => getComputedStyle(document.documentElement).getPropertyValue('--tabs'));

test.describe('The lists’ width', () => {
  test.use({ viewport: { width: 1600, height: 800 } });

  test('Chat’s divider, at its list’s right edge, its rule the primary while pointed at, dragged or focused, sets the one width from 300 px, which the project list takes beside the centre, where its own divider sets it too, and in the narrow width’s drawer, which has none, and a reload keeps; a phone has none', async ({
    page,
    people,
    projectList,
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

    // One width for both: the project list stands at it beside the centre, and its divider sets it.
    await shell.projectsTab.click();
    await expect(shell.side).toBeVisible();
    expect((await shell.side.boundingBox())!.width).toBe(360);
    expect((await shell.centre.boundingBox())!.x).toBe(360);
    await expect(projectList.divider).toHaveAttribute('aria-valuenow', '360');
    await projectList.drag(24, false);
    await expect.poll(async () => (await shell.side.boundingBox())!.width).toBe(384);
    await page.mouse.up();
    await expect(projectList.divider).toHaveAttribute('aria-valuenow', '384');

    // Kept in the browser: a reload finds it, and the narrow width's drawer opens at it, with no divider.
    await page.setViewportSize({ width: 1100, height: 800 });
    await page.reload();
    await expect(shell.drawerToggle).toBeVisible();
    await shell.drawerToggle.click();
    await expect.poll(async () => (await shell.side.boundingBox())?.x).toBe(0);
    expect((await shell.side.boundingBox())!.width).toBe(384);
    await expect(projectList.divider).toHaveCount(0);

    await page.setViewportSize({ width: 1600, height: 800 });
    await chatScreen.open();
    await expect(divider).toHaveAttribute('aria-valuenow', '384');
    expect(await list.width()).toBe(384);

    await page.setViewportSize({ width: 400, height: 800 });
    await expect(chatScreen.root).toBeVisible();
    await expect(divider).toHaveCount(0);
  });
});
