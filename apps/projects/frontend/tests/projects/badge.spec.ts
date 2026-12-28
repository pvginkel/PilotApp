/**
 * A tab's badge (F1.4): the items waiting on the signed-in person, as the API counts them, a notice
 * not and none for the other person, and a ring while the only item it counts is folded on the
 * timeline, the timeline's "N open above" muted then (F11, F12.3), live on another page. How it is
 * drawn, orange, blue and as a ring, is src/components/projects/tab-badge.browser.test.tsx's, the
 * muted chip src/components/timeline/open-above-muted.browser.test.tsx's.
 */

import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';
import { createDeploymentSseHelper } from '../support/helpers/deployment-sse';
import { ProjectListPage } from '../support/page-objects/project-list-page';
import { TimelinePage } from '../support/page-objects/timeline-page';
import { projectAddress } from '../support/projects';

const QUESTION = '```question id=Q1\n```\n';
const DECISION = '```decision id=D1\noptions:\n  - Dome\n  - Tunnel\n```\n';

test.describe('A tab’s badge', () => {
  test('counts the items waiting on you: not a notice, nor an item for the other person', { tag: ['@core', '@wire'] }, async ({
    people,
    projects,
    projectList,
  }) => {
    const ben = makeUnique('ben', 8);
    await people.other(ben, 'Ben Example');
    const me = await people.signIn();
    const name = makeUnique('Badge');
    const id = await projects.makeWithSession({ name, members: [me.handle!, ben] });
    await projects.place(id, { kind: 'question', title: 'Which lake?', text: QUESTION });
    await projects.place(id, { kind: 'decision', title: 'Which tent?', text: DECISION });
    await projects.place(id, { kind: 'notice', title: 'News', text: 'One.\n' });
    await projects.place(id, { kind: 'question', title: 'Hers', text: `---\nfor: ${ben}\n---\n\n${QUESTION}` });
    await projectList.open(id);

    const badge = projectList.badge(name);
    await expect(badge).toHaveText('2');
    await expect(badge).toHaveAttribute('title', '2 waiting on you');
    await expect(badge).toHaveAttribute('data-urgent', 'false');
    expect((await projects.list()).find((tab) => tab.id === id)!.badge).toEqual({ count: 2, urgent: false, folded: 0 });
  });

  test('is a blue ring while the only item it counts is folded, urgent or not, and the timeline’s “N open above” muted, live on another page; an unfold or a second item fills it again', { tag: '@live' }, async ({
    context,
    people,
    projects,
    timeline,
  }) => {
    const me = await people.signIn();
    const name = makeUnique('Ring');
    const id = await projects.makeWithSession({ name, members: [me.handle!] });
    const storm = await projects.place(id, { kind: 'question', title: 'Move the camp?', text: `---\nurgent: true\n---\n\n${QUESTION}` });
    // A notice after it, taller than the window: at the timeline's end the question is out above.
    await projects.place(id, { kind: 'notice', title: 'News', text: `${Array.from({ length: 40 }, (_, index) => `Paragraph ${index + 1}.`).join('\n\n')}\n` });
    // The other page writes nothing: what it shows comes live.
    const other = await context.newPage();
    const otherTimeline = new TimelinePage(other);
    const badge = new ProjectListPage(other).badge(name);
    const chip = otherTimeline.openAbove;
    await other.goto(projectAddress(id));
    await createDeploymentSseHelper(other).ensureConnected();
    await expect(badge).toHaveText('1');
    await expect(badge).toHaveAttribute('data-ring', 'false');
    await expect(badge).toHaveAttribute('data-urgent', 'true');
    await expect(chip).toHaveText('1 open above');
    await expect(chip).toHaveAttribute('data-muted', 'false');
    await timeline.open(id);
    const item = timeline.item(storm);

    await item.kind.click();
    await expect(item.root).toHaveAttribute('data-folded', 'true');
    await expect(badge).toHaveAttribute('data-ring', 'true');
    await expect(badge).toHaveText('1');
    await expect(chip).toHaveAttribute('data-muted', 'true');
    await expect(chip).toHaveText('1 open above');

    // An unfold fills it again.
    await timeline.written('fold', storm);
    await item.root.click();
    await expect(item.root).toHaveAttribute('data-folded', 'false');
    await expect(badge).toHaveAttribute('data-ring', 'false');
    await expect(chip).toHaveAttribute('data-muted', 'false');

    // A second item counted, the first folded again, fills it too.
    await timeline.written('unfold', storm);
    await item.kind.click();
    await expect(item.root).toHaveAttribute('data-folded', 'true');
    await expect(badge).toHaveAttribute('data-ring', 'true');
    await projects.place(id, { kind: 'question', title: 'Which tent?', text: QUESTION });
    await expect(badge).toHaveText('2');
    await expect(badge).toHaveAttribute('data-ring', 'false');
    await expect(chip).toHaveAttribute('data-muted', 'false');
    expect((await projects.list()).find((tab) => tab.id === id)!.badge).toEqual({ count: 2, urgent: true, folded: 1 });
  });
});
