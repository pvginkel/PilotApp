/**
 * The phone's home (F98.5, F98.6, F1.6, F2.8, F128.2). On a phone the bare address is the home, the
 * page the phone opens on at launch, under Pilot's bar and over the navigation, both the shell's, which no
 * other screen of a project's has. A row opens its project's Timeline over the
 * home, never the tab it was left on; Back from the Timeline shows the home, never the project before, so
 * that one project leads to another through it alone, and the head's arrow shows it from any tab. A
 * reload keeps where you were. A project's address reached cold lies over the home, the home's entry put
 * under it, and the shell's profile page lies over it too. Finished and Archived open from their rows at the
 * list's foot, each a view of its own pushed over the home and its bar, an entry that a reload keeps and
 * Back from a project opened there returns to, its arrow back, Esc and Back taking it off. Off a phone the
 * bare address still opens the project the browser remembers, and a window narrowed to a phone's width
 * puts the home under the project it shows. What the home draws, its find fields and the tint of a dropped
 * connection over it are src/components/projects/phone-home.touch.test.tsx's, and that New project opens
 * over the home new-project.spec.ts's.
 */

import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';
import { projectAddress } from '../support/projects';

const PHONE = { width: 390, height: 844 };

test.describe('The phone’s home', () => {
  test.use({ viewport: PHONE, hasTouch: true });

  test('a row opens its project’s Timeline over the home, never the tab it was left on; Back and the head’s arrow show the home, never the project before', { tag: ['@core', '@flow'] }, async ({
    page,
    people,
    projects,
    projectList,
    projectHead,
    phoneTabs,
    shell,
    around,
  }) => {
    const me = await people.signIn();
    const a = makeUnique('A');
    const aId = await projects.makeWithSession({ name: a, members: [me.handle!] });
    const b = makeUnique('B');
    const bId = await projects.makeWithSession({ name: b, members: [me.handle!] });
    await shell.open('/');
    // Pilot's bar over the home stands for the top bar, and has no arrow to the home.
    await expect(shell.home).toBeVisible();
    await expect(around.homeHead).toBeVisible();
    await expect(around.tabs).toBeVisible();
    await expect(around.topBar).toHaveCount(0);
    await expect(shell.homeButton).toHaveCount(0);

    await projectList.tabName(a).tap();
    await expect(page).toHaveURL(projectAddress(aId));
    await expect(projectHead.name).toHaveText(a);
    await expect(phoneTabs.tab('timeline')).toHaveAttribute('aria-selected', 'true');
    await expect(shell.home).toHaveCount(0);
    await expect(around.homeHead).toHaveCount(0);
    await expect(around.tabs).toHaveCount(0);
    await phoneTabs.tab('chat').tap();
    await expect(phoneTabs.tab('chat')).toHaveAttribute('aria-selected', 'true');
    await page.reload();
    await expect(phoneTabs.tab('chat')).toHaveAttribute('aria-selected', 'true');

    await shell.homeButton.tap();
    await expect(page).toHaveURL('/projects');
    await expect(shell.home).toBeVisible();
    await projectList.tabName(b).tap();
    await expect(page).toHaveURL(projectAddress(bId));
    await page.goBack();
    await expect(page).toHaveURL('/projects');
    await expect(shell.home).toBeVisible();

    await projectList.tabName(a).tap();
    await expect(page).toHaveURL(projectAddress(aId));
    await expect(phoneTabs.tab('timeline')).toHaveAttribute('aria-selected', 'true');
    await shell.homeButton.tap();
    await expect(page).toHaveURL('/projects');
    await page.goForward();
    await expect(page).toHaveURL(projectAddress(aId));
    await page.goBack();
    await expect(page).toHaveURL('/projects');
  });

  test('a project’s address reached cold lies over the home, the home’s entry put under it, and so does the profile page, opened from the home’s avatar or reached cold', { tag: '@flow' }, async ({
    page,
    people,
    projects,
    projectHead,
    profile,
    shell,
    around,
  }) => {
    const me = await people.signIn();
    const name = makeUnique('Cold');
    const id = await projects.makeWithSession({ name, members: [me.handle!] });

    await page.goto(projectAddress(id));
    await expect(projectHead.name).toHaveText(name);
    await page.goBack();
    await expect(page).toHaveURL('/projects');
    await expect(shell.home).toBeVisible();
    await page.goForward();
    await expect(projectHead.name).toHaveText(name);

    await profile.open();
    await expect(profile.root).toBeVisible();
    await profile.back.tap();
    await expect(page).toHaveURL('/projects');
    await expect(shell.home).toBeVisible();

    await around.user.tap();
    await around.profileItem.tap();
    await expect(page).toHaveURL('/profile');
    await page.goBack();
    await expect(page).toHaveURL('/projects');
    await expect(shell.home).toBeVisible();
  });

  for (const [kind, name] of [['finished', 'Finished'], ['archived', 'Archived']] as const) {
    test(`${name} opens from its row at the list’s foot as a view over the home and its bar, a reload keeping it; its arrow, Esc and Back take it off, and its row opens the project over it, Back returning to it`, { tag: '@flow' }, async ({
      page,
      people,
      projects,
      projectList,
      projectHead,
      shell,
      around,
    }) => {
      const me = await people.signIn();
      const mine = makeUnique('Mine');
      await projects.make({ name: mine, members: [me.handle!] });
      const ended = makeUnique(name);
      const endedId = await projects.make({ name: ended, ...(kind === 'archived' ? { archived: true } : { state: 'finished' }), members: [me.handle!] });
      await shell.open('/');
      // The list read, its rows standing where they stay.
      await expect(projectList.tab(mine)).toBeVisible();
      await expect(projectList.tab(ended)).toHaveCount(0);

      const view = projectList.view(kind);
      await projectList.row(kind).root.tap();
      await expect(view.root).toBeVisible();
      await expect(page).toHaveURL('/projects');
      await expect(around.homeHead).toHaveCount(0);
      expect((await view.root.boundingBox())!).toMatchObject({ x: 0, y: 0, width: PHONE.width });
      await expect(view.root.getByRole('heading')).toHaveText(name);
      await expect(projectList.tab(ended, view.root)).toBeVisible();
      await expect(projectList.tab(mine)).toHaveCount(0);
      await page.reload();
      await expect(projectList.tab(ended, view.root)).toBeVisible();

      await view.back.tap();
      await expect(view.root).toHaveCount(0);
      await expect(around.homeHead).toBeVisible();
      await expect(projectList.tab(mine)).toBeVisible();
      await page.goForward();
      await expect(view.root).toBeVisible();
      await page.keyboard.press('Escape');
      await expect(view.root).toHaveCount(0);
      await expect(shell.home).toBeVisible();
      await page.goForward();
      await expect(view.root).toBeVisible();
      await page.goBack();
      await expect(view.root).toHaveCount(0);
      await expect(shell.home).toBeVisible();

      await page.goForward();
      await projectList.tabName(ended).tap();
      await expect(page).toHaveURL(projectAddress(endedId));
      await expect(kind === 'archived' ? projectHead.archived : projectHead.finished).toBeVisible();
      await shell.homeButton.tap();
      await expect(view.root).toBeVisible();
      await page.goBack();
      await expect(shell.home).toBeVisible();
    });
  }
});

test.describe('The bare address off a phone', () => {
  test('opens the project the browser remembers; narrowed to a phone’s width, the project lies over the home', { tag: '@flow' }, async ({
    page,
    people,
    projects,
    projectList,
    projectHead,
    phoneTabs,
    shell,
  }) => {
    const me = await people.signIn();
    await projects.make({ name: makeUnique('A'), members: [me.handle!] });
    const bName = makeUnique('B');
    const bId = await projects.makeWithSession({ name: bName, members: [me.handle!] });
    await projectList.open(bId);
    // The browser writes the project it remembers as the project's page mounts, past the list's ready.
    await expect(projectHead.name).toHaveText(bName);
    await shell.open('/');
    await expect(page).toHaveURL(projectAddress(bId));
    await expect(shell.home).toHaveCount(0);

    await page.setViewportSize(PHONE);
    await expect(phoneTabs.tab('timeline')).toHaveAttribute('aria-selected', 'true');
    await expect(page).toHaveURL(projectAddress(bId));
    await page.goBack();
    await expect(page).toHaveURL('/projects');
    await expect(shell.home).toBeVisible();
  });
});
