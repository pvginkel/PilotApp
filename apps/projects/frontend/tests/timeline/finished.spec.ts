/**
 * The Finished end (F5.3): once a project is finished its open items are done lines and its timeline
 * ends in "Finished · <stamp>", live, its tab under Finished (F1.5). The end as it is drawn, the
 * archive question under it (F5.6) and no urgent banner (F10.2), is
 * src/components/timeline/timeline-finished.browser.test.tsx's.
 */

import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';

const QUESTION = '```question id=Q1\n```\n';

test.describe('A finished project’s timeline', () => {
  test('reaches an open timeline when the project is finished elsewhere, its tab moving to Finished, which opens by itself no more than the list marks it', { tag: ['@core', '@live'] }, async ({
    people,
    projects,
    projectHead,
    projectList,
    timeline,
    deploymentSse,
  }) => {
    const me = await people.signIn();
    const name = makeUnique('Elsewhere');
    const id = await projects.makeWithSession({ name, members: [me.handle!] });
    const ask = await projects.place(id, { kind: 'question', title: 'Which lake?', text: QUESTION });
    await timeline.open(id);
    await deploymentSse.ensureConnected();
    await expect(projectList.tab(name, projectList.mine)).toBeVisible();
    await expect(timeline.finishedEnd).toHaveCount(0);

    await projects.transition(id, 'finished');
    await expect(timeline.item(ask).line).toBeVisible();
    await expect(timeline.finishedEnd).toBeVisible();
    await expect(projectHead.finished).toBeVisible();
    await expect(projectList.tab(name, projectList.mine)).toHaveCount(0);
    await expect(projectList.row('finished').count).toHaveText(String((await projects.list()).filter((tab) => tab.state === 'finished').length));
    await expect(projectList.view('finished').root).toHaveCount(0);
    await expect(projectList.foot.locator('[aria-current]')).toHaveCount(0);
    await projectList.row('finished').root.click();
    await expect(projectList.tab(name, projectList.view('finished').root)).toHaveAttribute('aria-current', 'page');
  });
});
