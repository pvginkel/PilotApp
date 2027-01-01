/**
 * The lists' one width off a phone (F175.7): Chat's divider at its list's right edge and the project
 * list's at the side column's, one piece, 300 px until set; one width for the project list and Chat's,
 * kept in the browser, the project list standing at it beside the centre and in the narrow width's
 * drawer, which has no divider; no divider on a phone. Where it stands, the colour of its rule, its
 * bounds, its arrow keys and a width held in for want of room are list-divider.browser.test.tsx's.
 */

import { test, expect } from '../support/fixtures';

test.describe('The lists’ width', () => {
  test.use({ viewport: { width: 1600, height: 800 } });

  test('Chat’s divider sets the lists’ one width from 300 px, which the project list takes beside the centre, where its own divider sets it too, and in the narrow width’s drawer, which has none, and a reload keeps; a phone has none', { tag: '@persist' }, async ({
    page,
    people,
    projectList,
    chatScreen,
    shell,
    around,
  }) => {
    await people.signIn();
    await chatScreen.open();
    const list = chatScreen.list;
    const divider = list.divider;

    // 300 px until set; dragged, the list follows as it goes, and keeps the width where it is let go.
    await expect(divider).toHaveAttribute('aria-valuenow', '300');
    expect(await list.width()).toBe(300);
    await list.drag(60, false);
    await expect.poll(() => list.width()).toBe(360);
    await page.mouse.up();
    await expect(divider).toHaveAttribute('aria-valuenow', '360');
    expect(await list.width()).toBe(360);
    expect((await chatScreen.conversation.boundingBox())!.x).toBe(360);

    // One width for both: the project list stands at it beside the centre, and its divider sets it.
    await around.projectsEntry.click();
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
