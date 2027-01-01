/**
 * A work item's session log (F69): at its own address, off a phone a popover over the tab showing, in
 * one place and of one size, closed by its cross or Esc, each at the address it was opened from. A done work
 * item's Debrief, there from its turn's end (F26.6), opens its debrief where the log opens, off a phone in
 * the popover's place and of its frame, the log's own head carrying no Debrief there (F26.9). The
 * popover's place and size, the same whichever item it opens from, are
 * src/components/overlay/session-log-place.browser.test.tsx's, what closes it
 * src/components/shared/pop-sheet.browser.test.tsx's, and how it sticks to its end
 * src/hooks/use-sticky-bottom.browser.test.tsx's.
 */

import { randomUUID } from 'node:crypto';
import { test, expect } from '../../support/fixtures';
import { makeUnique } from '../../support/helpers';
import { historyLength } from '../../support/history';
import { projectAddress } from '../../support/projects';
import { debriefAddress } from '../../support/page-objects/debrief-page';
import { documentAddress } from '../../support/page-objects/overlay-page';
import { sessionLogAddress } from '../../support/page-objects/session-log-page';
import { ZONE, TITLE, clock, started, startIn } from './support';

test.use({ timezoneId: ZONE });

test.describe('A work item’s session log', () => {
  test('a debrief’s address of a done work item whose session gave none, or of no work item of the project, reads "The debrief did not load"', { tag: '@wire' }, async ({
    page,
    people,
    projects,
    controller,
    debrief,
  }) => {
    const { project, start } = await started({ people, projects });
    const work = await start();
    const { id: environment } = await projects.environment(project, work);
    await controller.finish(environment, 'claude-1');
    await expect.poll(async () => (await projects.item(project, work)).done?.cause).toBe('turn_ended');

    await page.goto(debriefAddress(project, work));
    await expect(debrief.failed).toHaveText('The debrief did not load.');
    await page.goto(debriefAddress(project, randomUUID()));
    await expect(debrief.failed).toHaveText('The debrief did not load.');
  });
});

/** A document long enough to be a card on the timeline. */
const card = (title: string) =>
  `---\ntitle: ${title}\n---\n\n${Array.from({ length: 12 }, (_, i) => `Paragraph ${i + 1} of ${title}, long enough to wrap onto a second line of the card.`).join('\n\n')}\n`;

/** The vertical middle of a box. */
const middle = (box: { y: number; height: number }) => box.y + box.height / 2;

test.describe('Off a phone, the session log’s popover', () => {
  // Tall enough that the timeline's last lines stand clear of the popover over it.
  test.use({ viewport: { width: 1280, height: 1200 } });

  test('gives way to a done work item’s debrief at its Debrief, in its place and of its frame, with no entry in the history, its own head carrying no Debrief; the Debrief again closes it, the item’s Open shows the log in its place again, and Esc gives the focus back to the Debrief', { tag: '@flow' }, async ({
    page,
    people,
    projects,
    controller,
    timeline,
    sessionLog,
    debrief,
    deploymentSse,
  }) => {
    const me = await people.signIn();
    const project = await projects.make({ name: makeUnique('Popover'), members: [me.handle!] });
    const work = await startIn(projects, project, 'running');
    const { id: environment } = await projects.environment(project, work);
    await projects.debrief(work, 'It went well, if slowly.');
    await timeline.open(project);
    await deploymentSse.ensureConnected();
    const item = timeline.item(work);
    // Given while its turn runs, the Debrief shows from the turn's end.
    await expect(item.work.line).toBeVisible();
    await expect(item.debrief).toHaveCount(0);
    await controller.finish(environment, 'claude-1');
    await expect(item.root).toHaveAttribute('data-state', 'done');
    await expect(item.debrief).toBeVisible();
    const { done } = await projects.item(project, work);
    const entries = await historyLength(page);

    await item.line.hover();
    await item.open.click();
    await expect(sessionLog.log).toBeVisible();
    await expect(sessionLog.debrief).toHaveCount(0);
    const frame = (await sessionLog.overlay.boundingBox())!;
    // Over the timeline in the project's screen: centred on its column, and between the stage's top and bottom.
    const [stage, column] = [(await timeline.root.locator('xpath=..').boundingBox())!, (await timeline.root.locator('.feed-inner').boundingBox())!];
    expect(frame.x + frame.width / 2).toBeCloseTo(column.x + column.width / 2, 0);
    expect(middle(frame)).toBeCloseTo(middle(stage), 0);

    await item.debrief.click();
    await expect(page).toHaveURL(debriefAddress(project, work));
    await expect(debrief.text).toHaveText('It went well, if slowly.');
    await expect(debrief.ended).toHaveText(clock(done!.at));
    await expect(sessionLog.log).toHaveCount(0);
    expect(await debrief.overlay.boundingBox()).toEqual(frame);
    await expect(timeline.root).not.toHaveAttribute('inert');
    expect(await historyLength(page)).toBe(entries);

    await item.line.hover();
    await item.open.click();
    await expect(page).toHaveURL(sessionLogAddress(project, work));
    await expect(sessionLog.log).toBeVisible();

    await item.debrief.click();
    await expect(debrief.text).toBeVisible();
    await item.debrief.click();
    await expect(debrief.overlay).toHaveCount(0);
    await expect(page).toHaveURL(projectAddress(project));

    await item.debrief.focus();
    await page.keyboard.press('Enter');
    await expect(debrief.overlay).toBeFocused();
    await page.keyboard.press('Escape');
    await expect(debrief.overlay).toHaveCount(0);
    await expect(item.debrief).toBeFocused();

    await item.debrief.click();
    await debrief.close.click();
    await expect(debrief.overlay).toHaveCount(0);
    await expect(page).toHaveURL(projectAddress(project));
    expect(await historyLength(page)).toBe(entries);
  });

  test('lies over the tab showing, which keeps its place in the line, in the same place as over the timeline; closing it shows the tab again at its address; another project closes it, and the row brings back the tab under it', { tag: '@flow' }, async ({
    page,
    people,
    projects,
    projectList,
    projectHead,
    timeline,
    docTabs,
    sessionLog,
  }) => {
    const me = await people.signIn();
    const name = makeUnique('Under');
    const otherName = makeUnique('Other');
    const project = await projects.makeWithSession({ name, members: [me.handle!] });
    const other = await projects.makeWithSession({ name: otherName, members: [me.handle!] });
    const packing = await projects.place(project, { kind: 'document', title: 'Packing', text: card('Packing') });
    const work = await projects.startWork(project, { title: TITLE, brief: 'Survey the stylesheets.', cwd: '/work/Example' });
    const tab = page.locator('[data-testid="overlay"][role="tabpanel"]');
    await timeline.open(project);
    await timeline.item(packing).card.open.click();
    await expect(tab.getByTestId('overlay.title')).toHaveText('Packing');
    // Over the timeline, the tab line showing as it does over the tab.
    await docTabs.first.click();
    await timeline.item(work).work.sessionLog.click();
    const overTimeline = (await sessionLog.overlay.boundingBox())!;
    await sessionLog.close.click();
    await docTabs.document(packing).show.click();

    // Reached cold, over the tab the line showed last.
    await sessionLog.open(project, work);
    await expect(sessionLog.item).toHaveText(TITLE);
    await expect(docTabs.document(packing).show).toHaveAttribute('aria-selected', 'true');
    await expect(tab.getByTestId('overlay.title')).toHaveText('Packing');
    expect(await sessionLog.overlay.boundingBox()).toEqual(overTimeline);
    expect(
      await sessionLog.overlay.evaluate((pop) => {
        const box = pop.getBoundingClientRect();
        return pop.contains(document.elementFromPoint(box.x + box.width / 2, box.y + box.height / 2));
      }),
    ).toBe(true);

    await page.keyboard.press('Escape');
    await expect(sessionLog.overlay).toHaveCount(0);
    await expect(page).toHaveURL(await projects.linkAt(documentAddress(project, packing)));
    await expect(tab.getByTestId('overlay.title')).toHaveText('Packing');

    await page.goto(sessionLogAddress(project, work));
    await expect(sessionLog.item).toHaveText(TITLE);
    await projectList.tab(otherName).click();
    await expect(page).toHaveURL(projectAddress(other));
    await expect(projectHead.name).toHaveText(otherName);
    await expect(sessionLog.overlay).toHaveCount(0);
    await projectList.tab(name).click();
    await expect(page).toHaveURL(await projects.linkAt(documentAddress(project, packing)));
    await expect(tab.getByTestId('overlay.title')).toHaveText('Packing');
    await expect(sessionLog.overlay).toHaveCount(0);
  });
});
