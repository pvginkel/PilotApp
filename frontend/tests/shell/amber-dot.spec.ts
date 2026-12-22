/**
 * The amber dot on the way back to the list (F98.7): while any project's tile has its badge tinted
 * (F1.4), a dot in the badge's tint on the icon's corner, on a phone on every arrow to the home, a
 * project's head's, a new project's and the profile page's, and at the narrow width on the top
 * bar's drawer toggle. It comes with the first tinted badge, in any project, and goes with the
 * last, without a reload; a badge that is not tinted brings none, a ring among them, blue though its
 * item is urgent.
 */

import type { Locator, Page } from '@playwright/test';
import { test, expect } from '../support/fixtures';
import { cssColour } from '../support/contrast';
import { makeUnique } from '../support/helpers';
import type { DeploymentSseHelper } from '../support/helpers/deployment-sse';
import type { Projects } from '../support/projects';

const QUESTION = '```question id=Q1\n```\n';
const URGENT = `---\nurgent: true\n---\n\n${QUESTION}`;

/**
 * Two projects of the person's, the first with a question waiting on them and its badge blue: the
 * worker's database is never reset, so every project it lists is archived first, `bringBack` after.
 */
async function twoProjects(projects: Projects, member: string) {
  const archived = await projects.archiveListed();
  const calm = await projects.makeWithSession({ name: makeUnique('Calm'), members: [member] });
  await projects.place(calm, { kind: 'question', title: 'Which lake?', text: QUESTION });
  const other = await projects.makeWithSession({ name: makeUnique('Other'), members: [member] });
  return { archived, calm, other };
}

/**
 * The dot comes with the first tinted badge, in another project, live; stands while one is left, as
 * a reload reads it; and goes with the last, live.
 */
async function expectDotFollowsTint(
  page: Page,
  sse: DeploymentSseHelper,
  dot: Locator,
  { projects, calm, other }: { projects: Projects; calm: string; other: string },
): Promise<void> {
  await sse.ensureConnected();
  await expect(dot).toHaveCount(0);
  const storm = await projects.place(other, { kind: 'question', title: 'Storm coming?', text: URGENT });
  await expect(dot).toBeVisible();
  await expect(dot).toHaveCSS('background-color', await cssColour(page, 'hsl(var(--urgent-text))'));
  const flood = await projects.place(calm, { kind: 'question', title: 'Flood coming?', text: URGENT });
  await projects.answer(storm, 'Q1', 'No');
  await page.reload();
  await sse.ensureConnected();
  await expect(dot).toBeVisible();
  await projects.answer(flood, 'Q1', 'No');
  await expect(dot).toHaveCount(0);
}

test.describe('The amber dot', () => {
  test.describe('on a phone', () => {
    test.use({ viewport: { width: 390, height: 844 }, hasTouch: true });

    test('stands on the head’s arrow to the home while any tile’s badge is tinted, coming and going live; and on a new project’s arrow and the profile page’s', async ({
      page,
      people,
      projects,
      projectHead,
      shell,
      deploymentSse,
    }) => {
      const me = await people.signIn();
      const { archived, calm, other } = await twoProjects(projects, me.handle!);
      try {
        await projectHead.open(calm);
        const dot = shell.homeButton.getByTestId('shell.home-button.dot');
        await expectDotFollowsTint(page, deploymentSse, dot, { projects, calm, other });

        // On the icon's corner, inside the button.
        await projects.place(other, { kind: 'question', title: 'Gale coming?', text: URGENT });
        await expect(dot).toBeVisible();
        const [button, icon, mark] = await Promise.all([shell.homeButton, shell.homeButton.locator('svg'), dot].map(async (each) => (await each.boundingBox())!));
        expect(mark.x).toBeGreaterThan(icon.x + icon.width / 2);
        expect(mark.y + mark.height / 2).toBeLessThan(icon.y + icon.height / 2);
        expect(mark.x + mark.width).toBeLessThanOrEqual(button.x + button.width);

        for (const address of ['/projects/draft-new', '/profile']) {
          await page.goto(address);
          await expect(shell.homeButton).toBeVisible();
          await expect(dot).toBeVisible();
        }
      } finally {
        await projects.bringBack(archived);
      }
    });
  });

  test.describe('at the narrow width', () => {
    test.use({ viewport: { width: 1000, height: 800 } });

    test('stands on the drawer’s toggle while any tile’s badge is tinted, coming and going live', async ({
      page,
      people,
      projects,
      timeline,
      shell,
      deploymentSse,
    }) => {
      const me = await people.signIn();
      const { archived, calm, other } = await twoProjects(projects, me.handle!);
      try {
        await timeline.open(calm);
        await expect(shell.drawerToggle).toBeVisible();
        const dot = shell.drawerToggle.getByTestId('shell.drawer-toggle.dot');
        await expectDotFollowsTint(page, deploymentSse, dot, { projects, calm, other });

        // The only item a badge counts folded, the badge is a blue ring, urgent or not (F1.4).
        const gale = await projects.place(other, { kind: 'question', title: 'Gale coming?', text: URGENT });
        await expect(dot).toBeVisible();
        await timeline.open(other);
        const item = timeline.item(gale);
        await item.kind.click();
        await expect(item.root).toHaveAttribute('data-folded', 'true');
        await expect(dot).toHaveCount(0);
        await item.root.click();
        await expect(item.root).toHaveAttribute('data-folded', 'false');
        await expect(dot).toBeVisible();
      } finally {
        await projects.bringBack(archived);
      }
    });
  });
});
