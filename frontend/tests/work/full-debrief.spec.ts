/**
 * A done work item's full debrief (F26.10): Full debrief in the debrief's head shows it at its address
 * under the debrief's, off a phone in the same frame, taller, with no entry in the browser's history,
 * its head's arrow back to the debrief; on a phone a view pushed over the debrief's. Its sections, their
 * rounds and their times are the read's (D159). How the debrief and the full one are drawn, and that a
 * row goes to its section, is src/components/overlay/debrief-sheet.browser.test.tsx's, and on a phone
 * debrief-sheet.touch.test.tsx's.
 */

import { randomUUID } from 'node:crypto';
import { test, expect } from '../support/fixtures';
import type { Controller } from '../support/controller';
import { makeUnique } from '../support/helpers';
import type { People } from '../support/people';
import { projectAddress, type DebriefEntry, type Projects } from '../support/projects';
import { debriefAddress, fullDebriefAddress } from '../support/page-objects/debrief-page';

const TITLE = 'Surveying the stylesheets';
const LONG = 'P1 · The schema and its migration, with a name long enough to be cut short in the table';

// Invented accounts, in the shapes the workflow gives: a section of its own, one of two rounds, an
// entry with neither words nor a result, a check's results, and a check's name again further on.
const ENTRIES: DebriefEntry[] = [
  { section: 'The preparer', round: 1, role: 'plan-preparer', duration: 1020, words: 'A clear slice, which made this pleasant.' },
  { section: LONG, round: 1, role: 'code-writer', duration: 2400, words: 'The migration went in **cleanly**.\n\nThe review found one thing.' },
  { section: LONG, round: 1, role: 'code-reviewer', duration: 600, words: 'One finding: the downgrade kept the column.' },
  { section: LONG, round: 2, role: 'code-writer', duration: 300, words: 'A small fix, and a fair one.', why: 'The reviewer found the downgrade kept the column' },
  { section: 'P2 · The screens', round: 1, role: 'code-writer', duration: 6000 },
  { section: 'Completion check', round: 1, role: 'sweep', duration: 540, passed: true },
  { section: 'Completion check', round: 1, role: 'consult', duration: 45, words: 'It felt done to me.' },
  { section: 'Completion check', round: 2, role: 'sweep', duration: 1140, passed: false, why: 'The consult committed a fix, so the sweep runs again' },
  { section: 'Completion check', round: 2, role: 'test-fixer', duration: 1380, words: 'A longer wait settled it, though it felt like a patch.' },
  { section: 'P3 · An appended phase', round: 1, role: 'code-writer', duration: 900, words: 'Quick and plain.' },
  { section: 'Completion check', round: 4, role: 'sweep', duration: 0, passed: true, why: 'Red again: the consult added P3' },
];

const NAMES = ['The preparer', LONG, 'P2 · The screens', 'Completion check', 'P3 · An appended phase', 'Completion check'];

interface Fixtures {
  people: People;
  projects: Projects;
  controller: Controller;
}

/** A project with a work item done whose session gave a debrief of `ENTRIES`. */
async function debriefed({ people, projects, controller }: Fixtures) {
  const me = await people.signIn();
  const project = await projects.make({ name: makeUnique('Debrief'), members: [me.handle!] });
  const work = await projects.startWork(project, { title: TITLE, brief: 'Survey the stylesheets.', cwd: '/work/Example' });
  await expect.poll(async () => (await projects.work(project, work)).state).toBe('running');
  const { id: environment } = await projects.environment(project, work);
  await projects.debrief(work, 'It went well, if slowly.', ENTRIES);
  await controller.finish(environment, 'claude-1');
  await expect.poll(async () => (await projects.item(project, work)).done?.cause).toBe('turn_ended');
  return { project, work };
}

test.describe('Off a phone, the full debrief', () => {
  // Tall enough that the full debrief's frame stands taller than the session log's.
  test.use({ viewport: { width: 1280, height: 1000 } });

  test('is the debrief’s Full debrief; it shows in the same frame, taller, with no entry in the history, its arrow back to the debrief; Esc closes it and gives the focus back to the Debrief', { tag: ['@core', '@flow'] }, async ({
    page,
    people,
    projects,
    controller,
    timeline,
    debrief,
  }) => {
    const { project, work } = await debriefed({ people, projects, controller });
    await timeline.open(project);
    const item = timeline.item(work);
    const entries = await page.evaluate(() => history.length);

    await item.debrief.click();
    await expect(debrief.text).toBeVisible();
    const frame = (await debrief.overlay.boundingBox())!;

    await debrief.full.click();
    await expect(page).toHaveURL(fullDebriefAddress(project, work));
    await expect(debrief.title).toHaveText('Full debrief');
    await expect(debrief.text).toHaveCount(0);
    await expect(debrief.rows).toHaveCount(NAMES.length);
    await expect(debrief.overlay).toBeFocused();
    const tall = (await debrief.overlay.boundingBox())!;
    expect(tall.x).toBe(frame.x);
    expect(tall.width).toBe(frame.width);
    expect(tall.height).toBeGreaterThan(frame.height);
    expect(await page.evaluate(() => history.length)).toBe(entries);

    await debrief.back.click();
    await expect(page).toHaveURL(debriefAddress(project, work));
    await expect(debrief.text).toBeVisible();
    await expect(debrief.back).toHaveCount(0);
    expect(await debrief.overlay.boundingBox()).toEqual(frame);
    expect(await page.evaluate(() => history.length)).toBe(entries);

    await debrief.full.click();
    await expect(debrief.rows).toHaveCount(NAMES.length);
    await page.keyboard.press('Escape');
    await expect(debrief.overlay).toHaveCount(0);
    await expect(page).toHaveURL(projectAddress(project));
    await expect(item.debrief).toBeFocused();
    expect(await page.evaluate(() => history.length)).toBe(entries);
  });

  test('opens at its own address; a done work item’s whose session gave none, or no work item’s, reads “The debrief did not load”', { tag: '@flow' }, async ({
    page,
    people,
    projects,
    controller,
    debrief,
  }) => {
    const { project, work } = await debriefed({ people, projects, controller });
    await page.goto(fullDebriefAddress(project, work));
    await expect(debrief.title).toHaveText('Full debrief');
    // Its sections as the server gathers them from the entries, with their rounds and their times.
    await expect(debrief.rowNames).toHaveText(NAMES);
    await expect(debrief.rowRounds).toHaveText(['1', '2', '1', '2', '1', '1']);
    await expect(debrief.rowTimes).toHaveText(['17m', '55m', '1h 40m', '52m', '15m', '<1m']);
    await debrief.close.click();
    await expect(page).toHaveURL(projectAddress(project));

    const other = await projects.startWork(project, { title: 'Another survey', brief: 'Survey it again.', cwd: '/work/Example' });
    await expect.poll(async () => (await projects.work(project, other)).state).toBe('running');
    const { id: environment } = await projects.environment(project, other);
    await controller.finish(environment, 'claude-1');
    await expect.poll(async () => (await projects.item(project, other)).done?.cause).toBe('turn_ended');
    await page.goto(fullDebriefAddress(project, other));
    await expect(debrief.failed).toHaveText('The debrief did not load.');
    await page.goto(fullDebriefAddress(project, randomUUID()));
    await expect(debrief.failed).toHaveText('The debrief did not load.');
  });
});

test.describe('On a phone, the full debrief', () => {
  const PHONE = { width: 390, height: 844 };
  test.use({ viewport: PHONE, hasTouch: true });

  test('is a view pushed over the debrief’s at the debrief’s Full debrief, over the whole screen, its arrow back to the debrief and the debrief’s to the timeline', { tag: '@flow' }, async ({
    page,
    people,
    projects,
    controller,
    timeline,
    debrief,
    projectHead,
    phoneTabs,
  }) => {
    const { project, work } = await debriefed({ people, projects, controller });
    await timeline.open(project);

    await timeline.item(work).debrief.tap();
    await expect(page).toHaveURL(debriefAddress(project, work));
    await expect(debrief.full).toBeVisible();
    await debrief.full.tap();
    await expect(page).toHaveURL(fullDebriefAddress(project, work));
    await expect(debrief.title).toHaveText('Full debrief');
    const [view, head, tabs] = await Promise.all([debrief.overlay, projectHead.root, phoneTabs.root].map(async (each) => (await each.boundingBox())!));
    expect(view).toMatchObject({ x: 0, y: head.y, width: PHONE.width });
    expect(view.y + view.height).toBe(tabs.y + tabs.height);

    await debrief.back.tap();
    await expect(page).toHaveURL(debriefAddress(project, work));
    await expect(debrief.text).toHaveText('It went well, if slowly.');
    await debrief.back.tap();
    await expect(debrief.overlay).toHaveCount(0);
    await expect(page).toHaveURL(projectAddress(project));
  });
});
