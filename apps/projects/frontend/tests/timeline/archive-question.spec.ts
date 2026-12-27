/**
 * The archive question (F5.6, D061) through the app: after a finish, one question of the server's,
 * "Archive the project?", which the project's badge counts, and whose Archive, chosen and then sent
 * (F32.3), archives the project as the menu's Archive does, its tab leaving Finished for Archived
 * (F128.1). How it stands under the end divider, its Keep and its two buttons opened at its address
 * are src/components/timeline/archive-question.browser.test.tsx's. Pilot's Finish and archive places
 * none (F5.4): the divider ends the timeline, and the question of a finish before a Reopen keeps its
 * place among the items (src/components/timeline/rows.test.ts).
 */

import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';

test.describe('The archive question', () => {
  test('Archive, chosen and then sent, takes the project out of Finished for Archived, as the menu’s Archive does', { tag: ['@core', '@wire'] }, async ({
    people,
    projects,
    projectHead,
    projectList,
    timeline,
  }) => {
    const me = await people.signIn();
    const name = makeUnique('Archived');
    const id = await projects.makeWithSession({ name, members: [me.handle!] });
    await projects.transition(id, 'finished');
    const question = (await projects.timeline(id)).items.at(-1)!;
    await timeline.open(id);
    await projectList.row('finished').root.click();
    const finished = projectList.view('finished').root;
    await expect(projectList.tab(name, finished)).toBeVisible();
    await expect(projectList.badge(name)).toHaveText('1');
    const item = timeline.item(question.id);

    await item.archiveQuestion.archive.click();
    await expect(item.archiveQuestion.archive).toHaveAttribute('data-chosen', 'true');
    await expect(projectHead.archived).toHaveCount(0);
    await expect(projectList.tab(name, finished)).toBeVisible();
    await item.archiveQuestion.send.click();

    await expect(projectHead.archived).toBeVisible();
    await expect(projectList.tab(name, finished)).toHaveCount(0);
    await expect(item.root).toHaveAttribute('data-state', 'done');
    await expect(item.said).toHaveText('Archive');
    await expect(item.undo).toHaveCount(0);
  });
});
