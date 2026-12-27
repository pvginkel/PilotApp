/**
 * The debrief's notice (F26.12, F26.13, F26.14): placed by the server once the pre-ruling pass after
 * the turn of the work item whose debrief completes its subject has ended, never at that work
 * item's done, an open box of its own, the Debrief's notebook and
 * "Notice" in its head, "Debrief · <subject>" its title; then each work item it carries, in
 * timeline order, its title and the time its stage took (F26.17); then Pilot's notable events as
 * Markdown, where the pass wrote any (F52.4); then Details, closed whenever the box is first drawn,
 * holding per work item a head with the item's title and the time its turn ended, the stage
 * session's debrief whole as prose, and Full debrief and Session log under it, opening where the
 * work item's Debrief and session log open, on a phone views pushed over the tabs; Read under the
 * whole. Read, it is
 * its line, the title and the time it was read with nothing behind it, and Undo reopens it; it
 * folds and Discuss quotes it as any item; it waits on nobody, left out of the badge and the
 * project's status, while "N open above" counts it until it is read (D186). The work items' lines
 * keep their Debrief (F26.6). The box as it is drawn is
 * src/components/timeline/debrief-notice.browser.test.tsx's, and on a phone, and its line once read,
 * debrief-notice-item.browser.test.tsx's.
 */

import { test, expect } from '../support/fixtures';
import type { Chats } from '../support/chats';
import type { Controller } from '../support/controller';
import { makeUnique } from '../support/helpers';
import { fullDebriefAddress } from '../support/page-objects/debrief-page';
import { sessionLogAddress } from '../support/page-objects/session-log-page';
import type { People } from '../support/people';
import { projectAddress, type Projects } from '../support/projects';

const SUBJECT = 'Slice 058 · The search page';
const PLANNING = 'Planning slice 058 · The search page';
const RUN = 'Running slice 058 · The search page';
const PLANNED = 'A clear slice to plan.\n\nThe **review** asked one question.';
const RAN = 'It went well, if slowly.';
const NOTABLE = 'The phone’s layout cost a round **again**, as it did in slice 057.\n\n- The review sent the page back once.\n- The plan left the layout open.';
const PHONE = { width: 390, height: 844 };

interface Fixtures {
  people: People;
  projects: Projects;
  controller: Controller;
  /** The job Pilot's server places after each work item's turn runs in the store and ends there. */
  chats: Chats;
}

/**
 * A work item started in the project, done at its turn's end, its session having given `words` as
 * its debrief, about `about`, and the pass after its turn ended, whose end places the notice.
 */
async function debriefed(
  { projects, controller, chats }: Fixtures,
  project: string,
  title: string,
  words: string,
  about: { subject?: string; completes?: boolean },
): Promise<string> {
  const work = await projects.startWork(project, { title, brief: 'Survey the search page.', cwd: '/work/Example' });
  await expect.poll(async () => (await projects.work(project, work)).state).toBe('running');
  const { id: environment } = await projects.environment(project, work);
  await projects.debrief(work, words, undefined, about);
  const passed = await chats.passing(project);
  await controller.finish(environment, 'claude-1');
  await expect.poll(async () => (await projects.item(project, work)).done?.cause).toBe('turn_ended');
  await passed();
  return work;
}

/** The project's debrief's notices, in timeline order. */
async function noticesIn(projects: Projects, project: string): Promise<string[]> {
  return (await projects.timeline(project)).items.filter((item) => item.kind === 'debrief_notice').map((item) => item.id);
}

/**
 * A project whose slice was planned and then run, each work item's debrief about the slice, the
 * planning's not completing it: the end of the run's pass placed one notice carrying both.
 */
async function plannedAndRun(fixtures: Fixtures) {
  const { people, projects } = fixtures;
  const me = await people.signIn();
  const name = makeUnique('Debriefs');
  const project = await projects.make({ name, members: [me.handle!] });
  const planning = await debriefed(fixtures, project, PLANNING, PLANNED, { subject: SUBJECT, completes: false });
  expect(await noticesIn(projects, project)).toEqual([]);
  const run = await debriefed(fixtures, project, RUN, RAN, { subject: SUBJECT });
  const [notice] = await noticesIn(projects, project);
  expect(notice).toBeDefined();
  return { name, project, planning, run, notice };
}

test.describe('The debrief’s notice', () => {
  test('is placed once the pass after the run’s turn has ended, never at the run’s done: the page shows it then, with no reload, the lines the pass wrote in it', { tag: ['@core', '@live'] }, async ({
    people,
    projects,
    controller,
    chats,
    timeline,
  }) => {
    const me = await people.signIn();
    const project = await projects.make({ name: makeUnique('Passing'), members: [me.handle!] });
    const work = await projects.startWork(project, { title: RUN, brief: 'Survey the search page.', cwd: '/work/Example' });
    await expect.poll(async () => (await projects.work(project, work)).state).toBe('running');
    const { id: environment } = await projects.environment(project, work);
    await projects.debrief(work, RAN, undefined, { subject: SUBJECT });
    const pass = await chats.pass(project);
    await controller.finish(environment, 'claude-1');
    await expect.poll(async () => (await projects.item(project, work)).done?.cause).toBe('turn_ended');

    // The run is done and its pass at work: no notice yet.
    await pass.running();
    expect(await noticesIn(projects, project)).toEqual([]);
    await timeline.open(project);
    await expect(timeline.item(work).root).toHaveAttribute('data-state', 'done');
    await expect(timeline.root.locator('[data-kind="debrief_notice"]')).toHaveCount(0);
    // The pass's lines show nowhere before its end.
    await projects.writeNotable(work, NOTABLE);
    expect(await noticesIn(projects, project)).toEqual([]);
    await expect(timeline.root.locator('[data-kind="debrief_notice"]')).toHaveCount(0);

    await pass.end();
    const [notice] = await noticesIn(projects, project);
    await expect(timeline.item(notice).title).toHaveText(`Debrief · ${SUBJECT}`);
    await expect(timeline.item(notice).stages).toHaveCount(1);
    await expect(timeline.item(notice).stage(work).title).toHaveText(RUN);
    await expect(timeline.item(notice).stage(work).time).toHaveText('<1m');
    await expect(timeline.item(notice).notable.locator('strong')).toHaveText('again');
    expect(await timeline.items.last().getAttribute('data-item-id')).toBe(notice);
  });

  test('under Details, Full debrief opens the work item’s full debrief and Session log its session log, where its Debrief and its line open them; Esc gives the focus back, Details open as it was', { tag: '@flow' }, async ({
    page,
    people,
    projects,
    controller,
    chats,
    timeline,
    debrief,
    sessionLog,
  }) => {
    const { project, planning, run, notice } = await plannedAndRun({ people, projects, controller, chats });
    await timeline.open(project);
    const item = timeline.item(notice);
    await item.debriefDetails.click();

    await item.carried(run).full.click();
    await expect(page).toHaveURL(fullDebriefAddress(project, run));
    await expect(debrief.title).toHaveText('Full debrief');
    await expect(debrief.item).toHaveText(RUN);
    await expect(debrief.rows).toHaveCount(1);
    await page.keyboard.press('Escape');
    await expect(debrief.overlay).toHaveCount(0);
    await expect(page).toHaveURL(projectAddress(project));
    await expect(item.carried(run).full).toBeFocused();

    await item.carried(planning).sessionLog.click();
    await expect(page).toHaveURL(sessionLogAddress(project, planning));
    await expect(sessionLog.item).toHaveText(PLANNING);
    await page.keyboard.press('Escape');
    await expect(sessionLog.overlay).toHaveCount(0);
    await expect(item.carried(planning).sessionLog).toBeFocused();
  });

  test('Read closes it to its line, with the time it was read, and Undo reopens it', { tag: '@wire' }, async ({ people, projects, controller, chats, timeline }) => {
    const { project, notice } = await plannedAndRun({ people, projects, controller, chats });
    await timeline.open(project);
    const item = timeline.item(notice);
    await expect(item.stages).toHaveCount(2);

    await item.read.click();
    await expect(item.root).toHaveAttribute('data-state', 'done');
    const done = (await projects.item(project, notice)).done!;
    expect(done.cause).toBe('marked');
    await expect(item.lineTime).toHaveAttribute('datetime', done.at);

    await item.line.hover();
    await item.undo.click();
    await expect(item.root).toHaveAttribute('data-state', 'open');
    await expect(item.stages).toHaveCount(2);
  });
});

test.describe('The debrief’s notice on a phone', () => {
  test.use({ viewport: PHONE, hasTouch: true });

  test('under Details, Full debrief and Session log push their views over the tabs, and Back takes each off', { tag: '@flow' }, async ({
    page,
    people,
    projects,
    controller,
    chats,
    timeline,
    debrief,
    sessionLog,
    projectHead,
    phoneTabs,
  }) => {
    const { project, planning, run, notice } = await plannedAndRun({ people, projects, controller, chats });
    await timeline.open(project);
    const item = timeline.item(notice);
    await item.debriefDetails.tap();

    await item.carried(run).full.tap();
    await expect(page).toHaveURL(fullDebriefAddress(project, run));
    await expect(debrief.title).toHaveText('Full debrief');
    await expect(debrief.item).toHaveText(RUN);
    const [view, head, tabs] = await Promise.all([debrief.overlay, projectHead.root, phoneTabs.root].map(async (each) => (await each.boundingBox())!));
    expect(view).toMatchObject({ x: 0, y: head.y, width: PHONE.width });
    expect(view.y + view.height).toBe(tabs.y + tabs.height);
    await debrief.back.tap();
    await expect(debrief.overlay).toHaveCount(0);
    await expect(page).toHaveURL(projectAddress(project));

    await item.carried(planning).sessionLog.tap();
    await expect(page).toHaveURL(sessionLogAddress(project, planning));
    await expect(sessionLog.item).toHaveText(PLANNING);
    await sessionLog.overlay.getByTestId('overlay.back').tap();
    await expect(sessionLog.overlay).toHaveCount(0);
    await expect(page).toHaveURL(projectAddress(project));
  });
});

