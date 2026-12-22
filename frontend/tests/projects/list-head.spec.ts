/**
 * The project list's head, Chat's (F1.8, F46.1): no title, but the find field, "Find a project",
 * then New project, an icon button of New chat's form, its icon the project glyph with a plus. The
 * field filters every group on the name the tab shows as one types, a draft's "New project"
 * included, a group with a match standing open while it has text, one muted line where none
 * matches, Esc clearing it; Finished and Archived are out of its reach, each a view with a field of
 * its own (list-views.spec.ts). The head scrolls with the tiles; the narrow width's drawer and the
 * phone's home draw the same head.
 */

import type { Locator } from '@playwright/test';
import { test, expect } from '../support/fixtures';
import { cssColour } from '../support/contrast';
import { makeUnique } from '../support/helpers';

// The mockup's `projectPlus`: the glyph's corners but the lower right one, its steps, and a plus there.
const PROJECT_PLUS = ['M3 7V5a2 2 0 0 1 2-2h2', 'M17 3h2a2 2 0 0 1 2 2v2', 'M7 21H5a2 2 0 0 1-2-2v-2', 'M7 7h5', 'M10 11h5', 'M13 15h2', 'M19 22v-6', 'M22 19h-6'];

/** The names on the tabs within `within`, in their order. */
const names = (within: Locator) => within.getByTestId('projects.tab.name');

test.describe('The project list’s head', () => {
  test('its find field filters every group on the name as one types, a draft’s shown name included, a group with a match standing open while it has text; Finished and Archived out of its reach; one muted line where none matches; Esc clears it', async ({
    page,
    people,
    projects,
    projectList,
  }) => {
    const me = await people.signIn();
    const token = makeUnique('Harbour');
    const [mine, draft, other, done, archived] = ['mine', 'draft', 'other', 'done', 'old'].map((each) => `${token} ${each}`);
    const mineId = await projects.make({ name: mine, members: [me.handle!] });
    await projects.make({ name: draft, state: 'draft', members: [me.handle!] });
    await projects.make({ state: 'draft', members: [me.handle!] });
    await projects.make({ name: other, members: ['ada'] });
    await projects.make({ name: done, state: 'finished', members: [me.handle!] });
    await projects.make({ name: archived, archived: true, members: [me.handle!] });
    await projectList.open(mineId);
    const others = projectList.group('others');
    const finished = await projectList.row('finished').root.textContent();

    await expect(projectList.find).toHaveAttribute('placeholder', 'Find a project');
    await expect(projectList.find).toHaveAccessibleName('Find a project');
    await expect(names(projectList.mine)).toHaveText([mine, draft, 'New project']);
    // Closed while the project on screen is not in it.
    await expect(others.toggle).toHaveAttribute('aria-expanded', 'false');

    // As it is typed, in any case: the group with a match stands open, the finished and the archived
    // projects are not the field's to find, and Finished keeps its count.
    await projectList.find.pressSequentially(token.toUpperCase());
    await expect(names(projectList.mine)).toHaveText([mine, draft]);
    await expect(others.toggle).toHaveAttribute('aria-expanded', 'true');
    await expect(names(others.root)).toHaveText([other]);
    await expect(projectList.tab(done)).toHaveCount(0);
    await expect(projectList.tab(archived)).toHaveCount(0);
    await expect(projectList.row('finished').root).toHaveText(finished!);
    await expect(projectList.none).toHaveCount(0);

    // A draft with no name yet is found by the name its tab shows; a group with no match goes.
    await projectList.find.fill('new proj');
    await expect(names(projectList.mine)).toHaveText(['New project']);

    await projectList.find.fill(`${token} draft`);
    await expect(names(projectList.mine)).toHaveText([draft]);
    await expect(others.root).toHaveCount(0);

    // With no text the list stands as it did, the group closed again.
    await projectList.find.fill('');
    await expect(names(projectList.mine)).toHaveText([mine, draft, 'New project']);
    await expect(others.toggle).toHaveAttribute('aria-expanded', 'false');

    await projectList.find.fill(done);
    await expect(names(projectList.mine)).toHaveCount(0);
    await expect(projectList.none).toHaveText(`No project matches “${done}”`);
    await expect(projectList.none).toHaveCSS('color', await cssColour(page, 'hsl(var(--muted-foreground))'));
    // The rows at the list's foot stand under it.
    await expect(projectList.foot.getByRole('button')).toHaveCount(2);

    await projectList.find.press('Escape');
    await expect(projectList.find).toHaveValue('');
    await expect(projectList.find).toBeFocused();
    await expect(projectList.none).toHaveCount(0);
    await expect(names(projectList.mine)).toHaveText([mine, draft, 'New project']);
  });

  test('is Chat’s list’s head: its field laid out as Chat’s, then New project, of New chat’s form, its icon the project glyph with a plus', async ({
    people,
    projects,
    projectList,
    shell,
    chatScreen,
  }) => {
    const me = await people.signIn();
    await projectList.open(await projects.make({ name: makeUnique('Mine'), members: [me.handle!] }));

    /** The field's frame and its icon as drawn, the button's and its icon's sizes, and where each stands in its pane. */
    const drawn = async (input: Locator, button: Locator, pane: Locator) =>
      input.evaluate(
        (element, [buttonElement, paneElement]) => {
          const frame = element.closest('.find')!;
          const style = getComputedStyle(frame);
          const [box, icon, within, press, glyph] = [frame, frame.querySelector('svg.icon')!, paneElement!, buttonElement!, buttonElement!.querySelector('svg')!].map(
            (each) => each.getBoundingClientRect(),
          );
          return {
            height: box.height,
            border: style.borderTopWidth,
            radius: style.borderRadius,
            icon: [icon.left - box.left, icon.width],
            inset: [box.left - within.left, box.top - within.top],
            size: getComputedStyle(element).fontSize,
            button: [press.left - box.right, press.width, press.height, press.top - box.top],
            glyph: [glyph.width, glyph.left - press.left, glyph.top - press.top],
          };
        },
        [await button.elementHandle(), await pane.elementHandle()],
      );

    await expect(projectList.newProject).toHaveAccessibleName('New project');
    await expect(projectList.newProject).toHaveAttribute('title', 'New project');
    expect(await projectList.newProject.locator('svg path').evaluateAll((paths) => paths.map((path) => path.getAttribute('d')))).toEqual(PROJECT_PLUS);
    const ours = await drawn(projectList.find, projectList.newProject, shell.side);
    // New project stands at the head's right, 8 px in.
    const [head, button] = await Promise.all([projectList.head.boundingBox(), projectList.newProject.boundingBox()]);
    expect(head!.x + head!.width - (button!.x + button!.width)).toBeCloseTo(8, 0);

    await chatScreen.open();
    expect(await drawn(chatScreen.list.find, chatScreen.list.newChat, chatScreen.list.root)).toEqual(ours);
  });

  test.describe('on a short window', () => {
    test.use({ viewport: { width: 1280, height: 640 } });

    test('scrolls with the tiles', async ({ people, projects, projectList, shell }) => {
      const me = await people.signIn();
      const token = makeUnique('Many');
      const ids: string[] = [];
      for (let index = 0; index < 12; index += 1) ids.push(await projects.make({ name: `${token} ${index}`, members: [me.handle!] }));
      await projectList.open(ids[0]);
      await expect(names(projectList.mine)).toHaveCount(12);
      const pane = shell.side.locator('.scroll-view');

      const before = (await projectList.head.boundingBox())!;
      await pane.evaluate((element) => (element.scrollTop = 100));
      await expect.poll(async () => (await projectList.head.boundingBox())!.y).toBeCloseTo(before.y - 100, 0);
    });
  });

  test.describe('at the narrow width', () => {
    test.use({ viewport: { width: 1000, height: 800 } });

    test('the drawer draws the same head, its field filtering the drawer’s list', async ({ people, projects, projectList, shell }) => {
      const me = await people.signIn();
      const token = makeUnique('Drawer');
      const mineId = await projects.make({ name: `${token} mine`, members: [me.handle!] });
      await projects.make({ name: `${token} other`, members: ['ada'] });
      await projectList.open(mineId);
      await shell.drawerToggle.click();

      await expect(projectList.newProject).toBeVisible();
      await projectList.find.fill(`${token} other`);
      await expect(names(projectList.mine)).toHaveCount(0);
      await expect(names(projectList.group('others').root)).toHaveText([`${token} other`]);
      await projectList.find.press('Escape');
      await expect(names(projectList.mine)).toHaveText([`${token} mine`]);
    });
  });

  test.describe('on a phone', () => {
    test.use({ viewport: { width: 390, height: 844 }, hasTouch: true });

    test('the home draws the same head, its field filtering the home’s list, Esc clearing it and leaving the home', async ({
      page,
      people,
      projects,
      projectList,
      shell,
    }) => {
      const me = await people.signIn();
      const token = makeUnique('Home');
      await projects.make({ name: `${token} lake`, members: [me.handle!] });
      await projects.make({ name: `${token} hill`, members: [me.handle!] });
      await shell.open('/');

      await expect(shell.homeList.locator(projectList.head)).toBeVisible();
      await expect(projectList.newProject).toBeVisible();
      await projectList.find.fill(`${token} hill`);
      await expect(names(projectList.mine)).toHaveText([`${token} hill`]);
      await projectList.find.fill('no such project');
      await expect(projectList.none).toHaveText('No project matches “no such project”');

      await page.keyboard.press('Escape');
      await expect(projectList.find).toHaveValue('');
      await expect(names(projectList.mine)).toHaveText([`${token} lake`, `${token} hill`]);
      await expect(shell.home).toBeVisible();
    });
  });
});
