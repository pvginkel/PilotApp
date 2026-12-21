/**
 * A work item's session log (F69): at its own address, off a phone a popover over the tab showing,
 * in one place and of one size, closed by its cross, Esc, a press outside it or its own button,
 * with no Discuss (F69.1). It sticks to its end until the reader scrolls up. A done work item's
 * Debrief opens its debrief where the log opens, off a phone in the popover's place and of its
 * frame, the log's own head carrying no Debrief there (F26.9).
 */

import { randomUUID } from 'node:crypto';
import { test, expect } from '../../support/fixtures';
import { cssColour } from '../../support/contrast';
import { makeUnique } from '../../support/helpers';
import { projectAddress } from '../../support/projects';
import { debriefAddress } from '../../support/page-objects/debrief-page';
import { documentAddress } from '../../support/page-objects/overlay-page';
import { sessionLogAddress } from '../../support/page-objects/session-log-page';
import { DrawnBar } from '../../support/scroll-bar';
import { ZONE, TITLE, text, toolUse, toolResult, started, startIn } from './support';

test.use({ timezoneId: ZONE });

test.describe('A work item’s session log', () => {
  test('sticks to its end while it grows, lets go when the reader scrolls up, and sticks again once they scroll back down', async ({
    page,
    people,
    projects,
    controller,
    sessionLog,
  }) => {
    const { project, start } = await started({ people, projects });
    const work = await start();
    const { id: environment } = await projects.environment(project, work);
    await sessionLog.open(project, work);
    const long = (n: number) => Array.from({ length: 60 }, (_, i) => `Paragraph ${i + 1} of survey ${n}.`).join('\n\n');

    await controller.play(environment, 'claude-1', [text('one', long(1))]);
    await expect(sessionLog.texts).toHaveCount(1);
    await expect.poll(async () => (await sessionLog.scroll()).fromBottom).toBeLessThanOrEqual(1);

    await sessionLog.body.hover();
    const unstuck = sessionLog.sticky(false);
    await page.mouse.wheel(0, -600);
    await unstuck;
    await controller.play(environment, 'claude-1', [text('two', long(2))]);
    await expect(sessionLog.texts).toHaveCount(2);
    // Not pinned: the text grew under the view.
    await expect.poll(async () => (await sessionLog.scroll()).fromBottom).toBeGreaterThan(1000);

    const stuck = sessionLog.sticky(true);
    await page.mouse.wheel(0, 100_000);
    await stuck;
    await controller.play(environment, 'claude-1', [text('three', long(3))]);
    await expect(sessionLog.texts).toHaveCount(3);
    await expect.poll(async () => (await sessionLog.scroll()).fromBottom).toBeLessThanOrEqual(1);
  });

  test('lets go of its end on a drag of its drawn bar and under the wheel over the bar, what streams in after growing under the view', async ({
    page,
    people,
    projects,
    controller,
    sessionLog,
  }) => {
    const { project, start } = await started({ people, projects });
    const work = await start();
    const { id: environment } = await projects.environment(project, work);
    await sessionLog.open(project, work);
    const long = (n: number) => Array.from({ length: 60 }, (_, i) => `Paragraph ${i + 1} of survey ${n}.`).join('\n\n');
    await controller.play(environment, 'claude-1', [text('one', long(1))]);
    await expect(sessionLog.texts).toHaveCount(1);
    await expect.poll(async () => (await sessionLog.scroll()).fromBottom).toBeLessThanOrEqual(1);
    const bar = new DrawnBar(page, sessionLog.body, 'overlay.scrollbar');

    await sessionLog.body.hover();
    const dragged = sessionLog.sticky(false);
    await bar.drag(page, -80);
    await dragged;
    await controller.play(environment, 'claude-1', [text('two', long(2))]);
    await expect(sessionLog.texts).toHaveCount(2);
    await expect.poll(async () => (await sessionLog.scroll()).fromBottom).toBeGreaterThan(1000);

    const stuck = sessionLog.sticky(true);
    await sessionLog.body.hover();
    await page.mouse.wheel(0, 100_000);
    await stuck;
    const { bar: track } = await bar.geometry();
    await page.mouse.move(track.x + track.width / 2, track.y + track.height / 2);
    const wheeled = sessionLog.sticky(false);
    await page.mouse.wheel(0, -600);
    await wheeled;
    await controller.play(environment, 'claude-1', [text('three', long(3))]);
    await expect(sessionLog.texts).toHaveCount(3);
    await expect.poll(async () => (await sessionLog.scroll()).fromBottom).toBeGreaterThan(1000);
  });

  test('at its end, opens a run of calls downward while its turn runs: the run’s line and the view stay where they stood, the end is let go, and what streams in after it grows under the view', async ({
    people,
    projects,
    controller,
    sessionLog,
  }) => {
    const { project, start } = await started({ people, projects });
    const work = await start();
    const { id: environment } = await projects.environment(project, work);
    await sessionLog.open(project, work);
    const long = (n: number) => Array.from({ length: 60 }, (_, i) => `Paragraph ${i + 1} of survey ${n}.`).join('\n\n');
    const reads = ['a', 'b', 'c'].flatMap((name) => [
      toolUse(`toolu_${name}`, 'Read', { file_path: `/work/Example/${name}.md` }),
      toolResult(`toolu_${name}`, `Stage ${name}.`),
    ]);
    await controller.play(environment, 'claude-1', [text('one', long(1)), ...reads]);
    const closed = sessionLog.runs.getByRole('button', { expanded: false });
    // The line's running words are held a moment (C1): what the run did stands before the view is measured.
    await expect(closed).toHaveText('Read 3 files · 3 steps');
    await expect.poll(async () => (await sessionLog.scroll()).fromBottom).toBeLessThanOrEqual(1);
    const top = () => sessionLog.body.evaluate((body) => body.scrollTop);
    const lineTop = async () => (await sessionLog.runs.boundingBox())!.y;
    const [view, run] = [await top(), await lineTop()];

    const letGo = sessionLog.sticky(false);
    await closed.click();
    await letGo;
    await expect(sessionLog.tools).toHaveCount(3);
    expect(await top()).toBe(view);
    expect(Math.abs((await lineTop()) - run)).toBeLessThan(1);
    expect((await sessionLog.scroll()).fromBottom).toBeGreaterThan(32);

    // The end let go, the turn's next text grows under the view.
    await controller.play(environment, 'claude-1', [text('two', long(2))]);
    await expect(sessionLog.texts).toHaveCount(2);
    await expect.poll(async () => (await sessionLog.scroll()).fromBottom).toBeGreaterThan(1000);
    expect(await top()).toBe(view);
    expect(Math.abs((await lineTop()) - run)).toBeLessThan(1);
  });

  test('draws a call’s line in one colour, its code in the mono face: the muted words’, and a failed call’s the destructive words’ throughout', async ({
    page,
    people,
    projects,
    controller,
    sessionLog,
  }) => {
    const { project, start } = await started({ people, projects });
    const work = await start();
    const { id: environment } = await projects.environment(project, work);
    await sessionLog.open(project, work);
    // Each call stands between two texts, a line of its own.
    await controller.play(environment, 'claude-1', [
      text('look', 'Looking.'),
      toolUse('toolu_read', 'Read', { file_path: '/work/Example/README.md' }),
      toolResult('toolu_read', '# Example'),
      text('tree', 'Now the tree.'),
      toolUse('toolu_status', 'Bash', { command: 'git status --short' }),
      toolResult('toolu_status', 'fatal: not a git repository', true),
      text('none', 'It is no repository.'),
    ]);
    await expect(sessionLog.tools).toHaveText(['Read …/Example/README.md', 'Ran git status --short — failed']);
    const [read, failed] = [sessionLog.tools.first(), sessionLog.tools.last()];
    await expect(read.locator('.mono')).toHaveText('…/Example/README.md');
    await expect(failed.locator('.mono')).toHaveText('git status --short');

    // The mouse off the lines: one under it takes the foreground.
    await page.mouse.move(0, 0);
    const [muted, destructive] = await Promise.all([
      cssColour(page, 'hsl(var(--muted-foreground))'),
      cssColour(page, 'hsl(var(--destructive-text))'),
    ]);
    for (const [call, colour] of [
      [read, muted],
      [failed, destructive],
    ] as const) {
      await expect(call.getByRole('button')).toHaveCSS('color', colour);
      await expect(call.locator('.mono')).toHaveCSS('color', colour);
      await expect(call.locator('.mono')).toHaveCSS('font-family', /monospace/);
    }
  });

  test('stays at its end when its view gets shorter, as under the keyboard or in a window made shorter; a reader who scrolled away keeps their place', async ({
    page,
    people,
    projects,
    controller,
    sessionLog,
  }) => {
    const { project, start } = await started({ people, projects });
    const work = await start();
    const { id: environment } = await projects.environment(project, work);
    await sessionLog.open(project, work);
    const long = Array.from({ length: 60 }, (_, i) => `Paragraph ${i + 1} of the survey.`).join('\n\n');
    await controller.play(environment, 'claude-1', [text('one', long)]);
    await expect(sessionLog.texts).toHaveCount(1);
    const view = () => sessionLog.body.evaluate((body) => ({ height: body.clientHeight, top: body.scrollTop, fromBottom: body.scrollHeight - body.scrollTop - body.clientHeight }));
    await expect.poll(async () => (await view()).fromBottom).toBeLessThanOrEqual(1);
    // Made shorter, the window stays 600 px high or more, a desktop's.
    const { width, height } = page.viewportSize()!;
    const tall = (await view()).height;

    await page.setViewportSize({ width, height: height - 100 });
    await expect.poll(async () => (await view()).height).toBeLessThan(tall);
    await expect.poll(async () => (await view()).fromBottom).toBeLessThanOrEqual(1);
    await page.setViewportSize({ width, height });
    await expect.poll(async () => (await view()).height).toBe(tall);
    await expect.poll(async () => (await view()).fromBottom).toBeLessThanOrEqual(1);

    await sessionLog.body.hover();
    const unstuck = sessionLog.sticky(false);
    await page.mouse.wheel(0, -600);
    await unstuck;
    const before = await view();
    await page.setViewportSize({ width, height: height - 100 });
    await expect.poll(async () => (await view()).height).toBeLessThan(tall);
    await page.evaluate(() => new Promise((drawn) => requestAnimationFrame(() => requestAnimationFrame(drawn))));
    const after = await view();
    expect(after.top).toBe(before.top);
    expect(after.fromBottom).toBe(before.fromBottom + (before.height - after.height));
  });

  test('an address that names no work item of the project reads "The session log did not load"', async ({
    page,
    people,
    projects,
    sessionLog,
  }) => {
    const me = await people.signIn();
    const project = await projects.make({ name: makeUnique('Log'), members: [me.handle!] });

    await page.goto(sessionLogAddress(project, randomUUID()));
    await expect(sessionLog.failed).toHaveText('The session log did not load.');
  });

  test('a debrief’s address of a done work item whose session gave none, or of no work item of the project, reads "The debrief did not load"', async ({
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

  test('lies over the timeline in one place and of one size whichever item it opens from — 90 % of the column’s text width, centred on it and between the stage’s top and bottom, at most 560 px high — and does not scroll with it; it has no Discuss, its title is bold, its cross is level with the title, closes it and adds no entry to the history', async ({
    page,
    people,
    projects,
    timeline,
    sessionLog,
  }) => {
    const me = await people.signIn();
    const project = await projects.makeWithSession({ name: makeUnique('Popover'), members: [me.handle!] });
    for (const title of ['Alpha', 'Bravo', 'Charlie', 'Delta', 'Echo', 'Foxtrot']) await projects.place(project, { kind: 'document', title, text: card(title) });
    const first = await projects.startWork(project, { title: TITLE, brief: 'Survey the stylesheets.', cwd: '/work/Example' });
    const second = await projects.startWork(project, { title: 'Surveying the scripts', brief: 'Survey the scripts.', cwd: '/work/Example' });
    await timeline.open(project);
    const entries = await page.evaluate(() => history.length);

    await timeline.item(first).work.sessionLog.click();
    await expect(page).toHaveURL(sessionLogAddress(project, first));
    await expect(sessionLog.item).toHaveText(TITLE);
    await expect(sessionLog.link).toHaveCount(0);
    await expect(sessionLog.discuss).toHaveCount(0);
    await expect(timeline.root).not.toHaveAttribute('inert');
    const stage = (await timeline.root.locator('xpath=..').boundingBox())!;
    const column = (await timeline.root.locator('.feed-inner').boundingBox())!;
    const box = (await sessionLog.overlay.boundingBox())!;
    expect(box.width).toBeCloseTo(0.9 * (column.width - 48), 0);
    expect(box.x + box.width / 2).toBeCloseTo(column.x + column.width / 2, 0);
    expect(box.height).toBeCloseTo(Math.min(560, stage.height - 32), 0);
    expect(box.height).toBe(560);
    expect(middle(box)).toBeCloseTo(middle(stage), 0);

    // The timeline scrolls under it, and it stays where it is.
    const scrolled = await timeline.root.evaluate((feed) => {
      const before = feed.scrollTop;
      feed.scrollTop = 0;
      return before - feed.scrollTop;
    });
    expect(scrolled).toBeGreaterThan(200);
    expect(await sessionLog.overlay.boundingBox()).toEqual(box);

    expect(await sessionLog.title.evaluate((title) => getComputedStyle(title).fontWeight)).toBe('600');
    const [title, close] = [(await sessionLog.title.boundingBox())!, (await sessionLog.close.boundingBox())!];
    expect(Math.abs(middle(close) - middle(title))).toBeLessThanOrEqual(1);

    await sessionLog.close.click();
    await expect(sessionLog.overlay).toHaveCount(0);
    await expect(page).toHaveURL(projectAddress(project));
    expect(await page.evaluate(() => history.length)).toBe(entries);

    await timeline.item(second).work.sessionLog.click();
    await expect(sessionLog.item).toHaveText('Surveying the scripts');
    expect(await sessionLog.overlay.boundingBox()).toEqual(box);
  });

  test('gives way to a done work item’s debrief at its Debrief, in its place and of its frame, with no entry in the history, its own head carrying no Debrief; the Debrief again closes it, the item’s Open shows the log in its place again, and Esc gives the focus back to the Debrief', async ({
    page,
    people,
    projects,
    controller,
    timeline,
    sessionLog,
    debrief,
  }) => {
    const me = await people.signIn();
    const project = await projects.make({ name: makeUnique('Popover'), members: [me.handle!] });
    const work = await startIn(projects, project, 'running');
    const { id: environment } = await projects.environment(project, work);
    await projects.debrief(work, 'It went well, if slowly.');
    await controller.finish(environment, 'claude-1');
    await expect.poll(async () => (await projects.item(project, work)).done?.cause).toBe('turn_ended');
    await timeline.open(project);
    const item = timeline.item(work);
    const entries = await page.evaluate(() => history.length);

    await item.line.hover();
    await item.open.click();
    await expect(sessionLog.log).toBeVisible();
    await expect(sessionLog.debrief).toHaveCount(0);
    const frame = (await sessionLog.overlay.boundingBox())!;

    await item.debrief.click();
    await expect(page).toHaveURL(debriefAddress(project, work));
    await expect(debrief.text).toHaveText('It went well, if slowly.');
    await expect(sessionLog.log).toHaveCount(0);
    expect(await debrief.overlay.boundingBox()).toEqual(frame);
    await expect(timeline.root).not.toHaveAttribute('inert');
    expect(await page.evaluate(() => history.length)).toBe(entries);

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
    expect(await page.evaluate(() => history.length)).toBe(entries);
  });

  test('closes on a press outside it, the press doing what it does, and on its own button; another item’s button shows that item’s log in its place; Esc gives the focus back to the button that opened it', async ({
    page,
    people,
    projects,
    timeline,
    panel,
    sessionLog,
  }) => {
    const me = await people.signIn();
    const project = await projects.makeWithSession({ name: makeUnique('Popover'), members: [me.handle!] });
    // Enough above the items that the timeline, opened at its end, has them under the popover's foot.
    for (let index = 0; index < 10; index += 1) {
      await projects.place(project, { kind: 'notice', title: `Notice ${index + 1}`, text: 'A notice that takes\n\na few lines.\n' });
    }
    const first = await projects.startWork(project, { title: TITLE, brief: 'Survey the stylesheets.', cwd: '/work/Example' });
    const second = await projects.startWork(project, { title: 'Surveying the scripts', brief: 'Survey the scripts.', cwd: '/work/Example' });
    await timeline.open(project);
    const [one, two] = [timeline.item(first).work.sessionLog, timeline.item(second).work.sessionLog];

    await one.click();
    await expect(sessionLog.item).toHaveText(TITLE);
    await two.click();
    await expect(page).toHaveURL(sessionLogAddress(project, second));
    await expect(sessionLog.item).toHaveText('Surveying the scripts');
    await two.click();
    await expect(sessionLog.overlay).toHaveCount(0);
    await expect(page).toHaveURL(projectAddress(project));

    await one.click();
    await expect(sessionLog.overlay).toBeVisible();
    await panel.documentsTab.click();
    await expect(sessionLog.overlay).toHaveCount(0);
    await expect(page).toHaveURL(projectAddress(project));
    await expect(panel.documentsTab).toHaveAttribute('aria-selected', 'true');
    await expect(panel.documentsTab).toBeFocused();

    await one.click();
    await expect(sessionLog.overlay).toBeFocused();
    await page.keyboard.press('Escape');
    await expect(sessionLog.overlay).toHaveCount(0);
    await expect(one).toBeFocused();
  });

  test('leaves the timeline where it was scrolled under it, closed by its cross, Esc or a press outside it, and a press on a card’s Open there opens the card', async ({
    page,
    people,
    projects,
    timeline,
    sessionLog,
  }) => {
    const me = await people.signIn();
    const project = await projects.makeWithSession({ name: makeUnique('Scrolled'), members: [me.handle!] });
    const cards: string[] = [];
    for (const title of ['Alpha', 'Bravo', 'Charlie', 'Delta', 'Echo', 'Foxtrot']) cards.push(await projects.place(project, { kind: 'document', title, text: card(title) }));
    const work = await projects.startWork(project, { title: TITLE, brief: 'Survey the stylesheets.', cwd: '/work/Example' });
    await timeline.open(project);
    const opener = timeline.item(work).work.sessionLog;
    // The timeline scrolled to its top under the popover, its opener off the stage.
    const toTop = () => timeline.root.evaluate((feed) => (feed.scrollTop = 0));
    const top = () => timeline.root.evaluate((feed) => feed.scrollTop);

    await opener.click();
    await toTop();
    await sessionLog.close.click();
    await expect(sessionLog.overlay).toHaveCount(0);
    await expect(opener).toBeFocused();
    expect(await top()).toBe(0);

    await opener.click();
    await toTop();
    await page.keyboard.press('Escape');
    await expect(sessionLog.overlay).toHaveCount(0);
    await expect(opener).toBeFocused();
    expect(await top()).toBe(0);

    await opener.click();
    await toTop();
    const pop = (await sessionLog.overlay.boundingBox())!;
    const stage = (await timeline.root.locator('xpath=..').boundingBox())!;
    let below: string | null = null;
    for (const id of cards) {
      const box = (await timeline.item(id).card.open.boundingBox())!;
      if (box.y > pop.y + pop.height && box.y + box.height < stage.y + stage.height) below = id;
    }
    expect(below).not.toBeNull();
    await timeline.item(below!).card.open.click();
    await expect(sessionLog.overlay).toHaveCount(0);
    await expect(page).toHaveURL(await projects.linkAt(documentAddress(project, below!)));
  });

  test('lies over the tab showing, which keeps its place in the line, in the same place as over the timeline; closing it shows the tab again at its address; another project closes it, and the row brings back the tab under it', async ({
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
