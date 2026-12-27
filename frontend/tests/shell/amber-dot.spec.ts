/**
 * The amber dot on the way back to the list (F98.7): while any project's tile has its badge tinted
 * (F1.4), a dot on every arrow to the home on a phone, a project's head's, a new project's and the
 * profile page's, and at the narrow width on the top bar's drawer toggle. It comes with the first
 * tinted badge, in any project, and goes with the last, without a reload; a badge that is not tinted
 * brings none. Its place and its tint are src/components/shell/list-dot.browser.test.tsx's, and which
 * badge is tinted, a ring never, blue though its item is urgent, src/hooks/use-projects.test.ts's.
 */

import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';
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

test.describe('The amber dot', () => {
  test.use({ viewport: { width: 390, height: 844 }, hasTouch: true });

  test('comes to the head’s arrow to the home with the first tinted badge, in another project, live; stands on a new project’s arrow, the profile page’s and the drawer’s toggle while one is left; and goes with the last, live', { tag: '@live' }, async ({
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
      await deploymentSse.ensureConnected();
      await expect(dot).toHaveCount(0);
      const storm = await projects.place(other, { kind: 'question', title: 'Storm coming?', text: URGENT });
      await expect(dot).toBeVisible();
      const flood = await projects.place(calm, { kind: 'question', title: 'Flood coming?', text: URGENT });
      await projects.answer(storm, 'Q1', 'No');

      for (const address of ['/projects/draft-new', '/profile']) {
        await page.goto(address);
        await expect(shell.homeButton).toBeVisible();
        await expect(dot).toBeVisible();
      }

      // At the narrow width the way back to the list is the drawer's toggle.
      await page.setViewportSize({ width: 1000, height: 800 });
      const onToggle = shell.drawerToggle.getByTestId('shell.drawer-toggle.dot');
      await expect(onToggle).toBeVisible();
      await deploymentSse.ensureConnected();
      await projects.answer(flood, 'Q1', 'No');
      await expect(onToggle).toHaveCount(0);
      await expect(shell.drawerToggle).toBeVisible();
    } finally {
      await projects.bringBack(archived);
    }
  });
});
