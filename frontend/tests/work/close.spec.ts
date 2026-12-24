/**
 * A stopped or failed work item closed for good (DB decision 78; slice 042's D1; DB 345): Close stands
 * beside Resume in a stopped or failed item's row, and asks first in the app's one question under
 * it, as Stop does (F67.1; ask.browser.test.tsx), Cancel taking the focus, Esc and Cancel dismissing the
 * question with the focus back on Close; its act Close for good, in the danger's colour, its words
 * its tooltip, closes the item for good: done, cancelled by the person, its quiet line led by the
 * cancelled mark, its kind's icon in the time's grey with a small cross at its foot (F13.1), with
 * no Undo and no Resume; it waits on nobody, so the badge loses it; and the server refuses a
 * Resume of it; a failed one's session stays failed. It closes no document: one its stopped run registered, Pilot's line until then,
 * is read at the close and is the person's, open with its text, and no job follows. Pilot's `stop_work` with a reason stops a running item and closes it in the same
 * act, its line carrying the reason under its title, live. Close stands disabled while the project
 * is archived. A worker's run whose turn ended while a document it registered is open has Close
 * among its done line's actions, kept on a phone and shown while it asks, its act's words its own,
 * that answering its documents no longer carries the run on, a tap on the question or on the page
 * under it opening nothing; confirmed, the line stands under the cancelled mark, done anew by
 * the person, the focus on its title, its document open. Close leaves the line when Pilot closes the
 * run with a reason and once no document of the run is open, live.
 */

import { randomUUID } from 'node:crypto';
import type { Locator } from '@playwright/test';
import type { Chats } from '../support/chats';
import { cssColour } from '../support/contrast';
import type { Controller } from '../support/controller';
import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';
import type { People } from '../support/people';
import { projectAddress, type Projects } from '../support/projects';

const TITLE = 'Surveying the stylesheets';
/** The words of Close for good, its tooltip, beside Resume and on a done line. */
const WORDS = 'Close it for good: it takes no Resume afterwards, and what it put to you stays open';
const LINE_WORDS = 'Close it for good: what it put to you stays open, and answering it no longer carries this run on';
const REASON = 'Replaced by the survey that takes the print sheets in';
const PITCH_PATH = '/work/Example/pitch.md';
const PITCH = '# Where do we pitch?\n\nThe lake or the hill.\n\n```question id=Q1\n```\n';
const SURVEY_PATH = '/work/Example/survey.md';
const SURVEY = '# The survey\n\nNine of ten want the lake.\n';

// Invented lines in `claude`'s shapes (backend/tests/fixtures/raw/), each naming its conversation.
const CONVERSATION = '2f6c8a13-5d7e-4b90-a1c4-6e8f0b2d4a57';
const line = (value: object, conversation = CONVERSATION) => JSON.stringify({ ...value, session_id: conversation });
const toolUse = (id: string, name: string, input: object) =>
  line({ type: 'assistant', message: { id: `msg_${id}`, content: [{ type: 'tool_use', id, name, input }] }, parent_tool_use_id: null });
const text = (conversation: string, id: string, words: string) =>
  line({ type: 'assistant', message: { id: `msg_${id}`, content: [{ type: 'text', text: words }] }, parent_tool_use_id: null }, conversation);

interface Fixtures {
  people: People;
  projects: Projects;
}

/** A project, signed in as its member. */
async function setUp({ people, projects }: Fixtures) {
  const me = await people.signIn();
  const name = makeUnique('Close');
  const project = await projects.make({ name, members: [me.handle!] });
  return { me, name, project };
}

/** A work item started in the project, once its session reads `state`. */
async function startIn(projects: Projects, project: string, state = 'running'): Promise<string> {
  const work = await projects.startWork(project, { title: TITLE, brief: 'Survey the stylesheets.', cwd: '/work/Example' });
  await expect.poll(async () => (await projects.work(project, work)).state).toBe(state);
  return work;
}

/** A work item of the project that a person stopped, its stopped turn ended. */
async function stoppedIn(projects: Projects, project: string): Promise<string> {
  const work = await startIn(projects, project);
  await projects.stop(work);
  await expect.poll(async () => (await projects.records(work)).records.at(-1)?.kind).toBe('result');
  return work;
}

/**
 * A worker's run in the project whose turn ended on the review it registered, once the pass after
 * that turn ended, the review then the person's: answers the run and the review. The run names a
 * conversation of its own: a worker's database outlives its specs, and a run whose conversation
 * has gone on, in any project, waits on nothing.
 */
async function waitingIn(projects: Projects, controller: Controller, chats: Chats, project: string) {
  const work = await startIn(projects, project);
  const { id: environment } = await projects.environment(project, work);
  await controller.putFile(environment, SURVEY_PATH, SURVEY);
  const survey = await projects.register(work, SURVEY_PATH);
  const passed = await chats.passing(project);
  await controller.play(environment, 'claude-1', [text(randomUUID(), 'wrote', 'The survey is written and registered.')]);
  await controller.finish(environment, 'claude-1');
  await passed();
  await expect.poll(async () => (await projects.work(project, work)).waiting_on_documents).toBe(true);
  return { work, survey };
}

/** The classes of the item body's parts, in order. */
async function bodyParts(item: Locator): Promise<string[]> {
  return item.locator('.item-body > *').evaluateAll((parts) => parts.map((part) => part.className));
}

test.describe('Close', () => {
  test('stands beside Resume on a stopped item and asks first in the one question under it, its act Close for good in the danger’s colour, Cancel taking the focus; Esc and Cancel dismiss the question, the focus back on Close, and nothing closes', async ({
    people,
    projects,
    timeline,
    page,
  }) => {
    const { project } = await setUp({ people, projects });
    const work = await stoppedIn(projects, project);
    await timeline.open(project);
    const tile = timeline.item(work);
    const item = tile.work;
    await expect(item.row).toHaveText('ResumeClose');
    await expect(item.close).toHaveText('Close');
    await expect(item.close.locator('svg')).toHaveClass(/\blucide-x\b/);

    await item.close.click();
    await expect(item.closeAsk.yes).toHaveText('Close for good');
    await expect(item.closeAsk.yes).toHaveAttribute('title', WORDS);
    await expect(item.closeAsk.yes).toHaveClass(/\bbtn-danger\b/);
    await expect(item.closeAsk.yes.locator('svg')).toHaveClass(/\blucide-x\b/);
    await expect(item.closeAsk.cancel).toHaveText('Cancel');
    await expect(item.closeAsk.cancel).toBeFocused();
    // The row stays as it is under the question, Close in it.
    expect(await bodyParts(tile.root)).toEqual(['item-head', 'item-title', 'work-line ended', 'item-actions']);
    await expect(item.row).toHaveText('ResumeClose');
    await expect(item.close).toHaveAttribute('aria-expanded', 'true');

    await page.keyboard.press('Escape');
    await expect(item.closeAsk.root).toHaveCount(0);
    await expect(item.close).toBeFocused();
    await expect(item.row).toHaveText('ResumeClose');

    await item.close.click();
    await item.closeAsk.cancel.click();
    await expect(item.closeAsk.root).toHaveCount(0);
    await expect(item.close).toBeFocused();
    const open = await projects.item(project, work);
    expect([open.done, open.work?.state]).toEqual([null, 'stopped']);
  });

  test('confirmed, closes the item for good: its quiet line under the grey cancelled mark with no Undo and no Resume, the focus on its title, the badge without it; the server refuses its Resume', { tag: '@core' }, async ({
    people,
    projects,
    timeline,
    projectList,
    deploymentSse,
    backendUrl,
    page,
  }) => {
    const { me, name, project } = await setUp({ people, projects });
    const work = await stoppedIn(projects, project);
    await timeline.open(project);
    await deploymentSse.ensureConnected();
    const tile = timeline.item(work);
    const item = tile.work;
    await expect(projectList.badge(name)).toHaveText('1');

    await item.close.click();
    await item.closeAsk.yes.click();

    await expect(tile.root).toHaveAttribute('data-state', 'done');
    await expect(tile.root).toHaveClass(/\bquiet\b/);
    await expect(item.closeAsk.root).toHaveCount(0);
    await expect(item.resume).toHaveCount(0);
    await expect(item.close).toHaveCount(0);
    await expect(tile.undo).toHaveCount(0);
    await expect(tile.lineTitle).toHaveText(TITLE);
    await expect(tile.lineTitle).toBeFocused();
    // The line leads with the cancelled mark, grey on a work item's quiet line too.
    const mark = tile.lineKind;
    await expect(mark).toHaveAttribute('title', 'Cancelled');
    await expect(mark).toHaveClass('kind-icon cancelled');
    await expect(mark.locator('g[mask] > svg')).toHaveClass(/\blucide-terminal\b/);
    await expect(mark.locator('svg.icon > path')).toHaveAttribute('d', 'm15 15 7 7M22 15l-7 7');
    await expect(mark).toHaveCSS('color', await cssColour(page, 'hsl(var(--muted-foreground))'));
    // A person's Close writes no reason.
    await expect(item.closeNote).toHaveCount(0);
    await expect(projectList.badge(name)).toHaveCount(0);

    const closed = await projects.item(project, work);
    expect([closed.done?.cause, closed.done?.by?.handle, closed.done?.undo, closed.work?.state, closed.work?.note]).toEqual([
      'cancelled',
      me.handle,
      false,
      'stopped',
      null,
    ]);
    const resume = await page.request.post(`${backendUrl}/api/sessions/${work}/resume`);
    expect(resume.status()).toBe(409);
    expect(((await resume.json()) as { error: string }).error).toBe(`Cannot resume ${TITLE} because it is closed for good`);
  });

  test('has the document its stopped run registered read: Pilot’s line while the item stands stopped, open and the person’s with its text once it is closed, and no job after it', async ({
    people,
    projects,
    controller,
    timeline,
    projectList,
    deploymentSse,
  }) => {
    const { name, project } = await setUp({ people, projects });
    const work = await startIn(projects, project);
    const { id: environment } = await projects.environment(project, work);
    await controller.putFile(environment, PITCH_PATH, PITCH);
    const pitch = await projects.register(work, PITCH_PATH);
    await projects.stop(work);
    await expect.poll(async () => (await projects.records(work)).records.at(-1)?.kind).toBe('result');
    await timeline.open(project);
    await deploymentSse.ensureConnected();
    const tile = timeline.item(work);
    const document = timeline.item(pitch);
    // A stopped run has read nothing: its document awaits its read.
    await expect(document.root).toHaveAttribute('data-state', 'pilots');

    await tile.work.close.click();
    await tile.work.closeAsk.yes.click();

    await expect(tile.root).toHaveAttribute('data-state', 'done');
    await expect(document.root).toHaveAttribute('data-state', 'open');
    await expect(document.title).toHaveText('Where do we pitch?');
    // The closed item waits on nobody; its document waits on the person.
    await expect(projectList.badge(name)).toHaveText('1');
    const items = (await projects.timeline(project)).items.filter((item) => item.kind !== 'opening');
    expect(items.map((item) => [item.id, item.done?.cause ?? null])).toEqual([
      [work, 'cancelled'],
      [pitch, null],
    ]);
  });

  test('stands beside Resume on a failed item with no environment, and closes it for good, its session staying failed', async ({
    people,
    projects,
    controller,
    timeline,
    deploymentSse,
  }) => {
    const { me, project } = await setUp({ people, projects });
    // The node at its cap refuses the create: the start fails with no environment.
    await controller.capped();
    const failed = await startIn(projects, project, 'failed');
    await controller.capped(false);
    await timeline.open(project);
    await deploymentSse.ensureConnected();
    const tile = timeline.item(failed);
    const item = tile.work;
    await expect(item.row).toHaveText('ResumeClose');

    await item.close.click();
    await expect(item.closeAsk.yes).toHaveAttribute('title', WORDS);
    await item.closeAsk.yes.click();

    await expect(tile.root).toHaveAttribute('data-state', 'done');
    await expect(tile.lineKind).toHaveClass('kind-icon cancelled');
    await expect(item.resume).toHaveCount(0);
    await expect(item.close).toHaveCount(0);
    const closed = await projects.item(project, failed);
    expect([closed.done?.cause, closed.done?.by?.handle, closed.done?.undo, closed.work?.state, closed.work?.environment]).toEqual([
      'cancelled',
      me.handle,
      false,
      'failed',
      null,
    ]);
  });

  test('stands disabled on the item Archive stopped, as Resume does, until Bring back', async ({ people, projects, timeline, deploymentSse }) => {
    const { project } = await setUp({ people, projects });
    const work = await startIn(projects, project);
    await timeline.open(project);
    await deploymentSse.ensureConnected();
    const item = timeline.item(work).work;

    await projects.transition(project, 'archived');
    await expect(item.close).toHaveText('Close');
    await expect(item.close).toBeDisabled();

    await projects.transition(project, 'brought_back');
    await expect(item.close).toBeEnabled();
  });
});

test.describe('A work item Pilot closed', () => {
  test('is stopped where it ran and closed in the same act, live: its line under the cancelled mark with Pilot’s reason under its title, the call’s line in the chat its effect', async ({
    people,
    projects,
    controller,
    timeline,
    chat,
    chats,
    deploymentSse,
  }) => {
    const me = await people.signIn();
    const project = await projects.makeWithSession({ name: makeUnique('Closed'), members: [me.handle!] });
    const work = await startIn(projects, project);
    await timeline.open(project);
    await deploymentSse.ensureConnected();
    const tile = timeline.item(work);
    await expect(tile.work.running).toBeVisible();

    const { session } = await chats.start(project, 'The other survey takes the print sheets in; drop this one.');
    await controller.play(chats.store, session, [toolUse('toolu_stop', 'mcp__pilot__stop_work', { item: work, reason: REASON })]);
    await chats.stopWork(project, work, { reason: REASON, toolUseId: 'toolu_stop' });

    await expect(tile.root).toHaveAttribute('data-state', 'done');
    await expect(tile.lineKind).toHaveClass('kind-icon cancelled');
    await expect(tile.work.closeNote).toHaveText(REASON);
    await expect(tile.undo).toHaveCount(0);
    await expect(chat.root.getByTestId('chat.tool').last()).toHaveText(`Closed · ${TITLE}`);

    const closed = await projects.item(project, work);
    expect([closed.done?.cause, closed.done?.by?.kind, closed.done?.undo, closed.work?.state, closed.work?.note]).toEqual([
      'cancelled',
      'agent',
      false,
      'stopped',
      REASON,
    ]);
    expect(closed.work?.stopped_by?.kind).toBe('agent');

    await controller.finish(chats.store, session, 'success', 'Closed it.');
    await chats.idle(project);
  });
});

test.describe('A run waiting on its documents', () => {
  test('has Close among its done line’s actions, which asks first in the one question under it, shown while it asks, Cancel taking the focus; Esc and Cancel dismiss the question, the focus back on Close, and nothing closes', async ({
    people,
    projects,
    controller,
    chats,
    timeline,
    page,
  }) => {
    const { project } = await setUp({ people, projects });
    const { work } = await waitingIn(projects, controller, chats, project);
    await timeline.open(project);
    const tile = timeline.item(work);
    const item = tile.work;
    await expect(tile.root).toHaveAttribute('data-state', 'done');
    await tile.line.hover();
    await expect(tile.lineClose).toHaveAccessibleName('Close');
    await expect(tile.lineClose).toHaveAttribute('title', 'Close');
    await expect(tile.lineClose.locator('svg')).toHaveClass(/\blucide-x\b/);

    await tile.lineClose.click();
    await expect(item.closeAsk.yes).toHaveText('Close for good');
    await expect(item.closeAsk.yes).toHaveAttribute('title', LINE_WORDS);
    await expect(item.closeAsk.yes).toHaveClass(/\bbtn-danger\b/);
    await expect(item.closeAsk.cancel).toHaveText('Cancel');
    await expect(item.closeAsk.cancel).toBeFocused();
    // Close stays shown while it asks, the mouse and the focus off the line, whole where the quiet
    // line's buttons are faded; the question stands under it.
    await expect(tile.lineClose).toBeVisible();
    await expect(tile.lineClose).toHaveCSS('opacity', '1');
    const close = (await tile.lineClose.boundingBox())!;
    const question = (await item.closeAsk.root.boundingBox())!;
    expect(question.y).toBeGreaterThanOrEqual(close.y + close.height);

    await page.keyboard.press('Escape');
    await expect(item.closeAsk.root).toHaveCount(0);
    await expect(tile.lineClose).toBeFocused();

    await tile.lineClose.click();
    await item.closeAsk.cancel.click();
    await expect(item.closeAsk.root).toHaveCount(0);
    await expect(tile.lineClose).toBeFocused();
    const open = await projects.item(project, work);
    expect([open.done?.cause, open.work?.waiting_on_documents]).toEqual(['turn_ended', true]);
  });

  test('confirmed, closes the run for good: its line under the grey cancelled mark, done anew by the person at the close, the focus on its title and no Close; its document stays open, the person’s', async ({
    people,
    projects,
    controller,
    chats,
    timeline,
    page,
  }) => {
    const { me, project } = await setUp({ people, projects });
    const { work, survey } = await waitingIn(projects, controller, chats, project);
    const ended = await projects.item(project, work);
    await timeline.open(project);
    const tile = timeline.item(work);
    const item = tile.work;

    await tile.line.hover();
    await tile.lineClose.click();
    await item.closeAsk.yes.click();

    const mark = tile.lineKind;
    await expect(mark).toHaveAttribute('title', 'Cancelled');
    await expect(mark).toHaveClass('kind-icon cancelled');
    await expect(mark.locator('g[mask] > svg')).toHaveClass(/\blucide-terminal\b/);
    await expect(mark).toHaveCSS('color', await cssColour(page, 'hsl(var(--muted-foreground))'));
    await expect(tile.root).toHaveClass(/\bquiet\b/);
    await expect(item.closeAsk.root).toHaveCount(0);
    await expect(tile.lineTitle).toBeFocused();
    // The focus in the line shows its actions, Close no more among them.
    await expect(tile.lineDiscuss).toBeVisible();
    await expect(tile.lineClose).toHaveCount(0);
    await expect(tile.undo).toHaveCount(0);
    // A person's Close writes no reason.
    await expect(item.closeNote).toHaveCount(0);

    const closed = await projects.item(project, work);
    expect([
      closed.done?.cause,
      closed.done?.by?.handle,
      closed.done?.undo,
      closed.work?.state,
      closed.work?.waiting_on_documents,
      closed.work?.note,
    ]).toEqual(['cancelled', me.handle, false, 'idle', false, null]);
    expect(Date.parse(closed.done!.at)).toBeGreaterThan(Date.parse(ended.done!.at));
    await expect(timeline.item(survey).root).toHaveAttribute('data-state', 'open');
    expect((await projects.item(project, survey)).done).toBeNull();
  });

  test('loses Close when Pilot closes the run with a reason, its question with it, live: the line under the cancelled mark, Pilot’s reason under its title', async ({
    people,
    projects,
    controller,
    chats,
    timeline,
    deploymentSse,
  }) => {
    const me = await people.signIn();
    const project = await projects.makeWithSession({ name: makeUnique('Closed'), members: [me.handle!] });
    const { work } = await waitingIn(projects, controller, chats, project);
    await timeline.open(project);
    await deploymentSse.ensureConnected();
    const tile = timeline.item(work);
    await tile.line.hover();
    await tile.lineClose.click();
    await expect(tile.work.closeAsk.root).toBeVisible();

    const { session } = await chats.start(project, 'The other survey covers the camp; drop this one.');
    await controller.play(chats.store, session, [toolUse('toolu_stop', 'mcp__pilot__stop_work', { item: work, reason: REASON })]);
    await chats.stopWork(project, work, { reason: REASON, toolUseId: 'toolu_stop' });

    await expect(tile.lineKind).toHaveClass('kind-icon cancelled');
    await expect(tile.work.closeAsk.root).toHaveCount(0);
    await expect(tile.lineClose).toHaveCount(0);
    await expect(tile.work.closeNote).toHaveText(REASON);
    const closed = await projects.item(project, work);
    expect([closed.done?.cause, closed.done?.by?.kind, closed.work?.state, closed.work?.note]).toEqual(['cancelled', 'agent', 'idle', REASON]);

    await controller.finish(chats.store, session, 'success', 'Closed it.');
    await chats.idle(project);
  });

  test('loses Close once no document of the run is open, live, its line as its turn ended it', async ({
    people,
    projects,
    controller,
    chats,
    timeline,
    deploymentSse,
  }) => {
    const { project } = await setUp({ people, projects });
    const { work, survey } = await waitingIn(projects, controller, chats, project);
    await timeline.open(project);
    await deploymentSse.ensureConnected();
    const tile = timeline.item(work);
    await tile.line.hover();
    await expect(tile.lineClose).toBeVisible();

    await projects.reviewed(survey);

    await expect(tile.lineClose).toHaveCount(0);
    await expect(tile.lineKind).not.toHaveClass(/\bcancelled\b/);
    const done = await projects.item(project, work);
    expect([done.done?.cause, done.work?.waiting_on_documents]).toEqual(['turn_ended', false]);
  });
});

test.describe('A run waiting on its documents on a phone', () => {
  test.use({ viewport: { width: 390, height: 844 } });

  test('keeps Close on its line, as Undo is kept, Open and Discuss gone; a tap on its question, or on the line under it, opens nothing', async ({
    people,
    projects,
    controller,
    chats,
    timeline,
    page,
  }) => {
    const { project } = await setUp({ people, projects });
    const { work } = await waitingIn(projects, controller, chats, project);
    await timeline.open(project);
    const tile = timeline.item(work);
    await expect(tile.lineClose).toBeVisible();
    await expect(tile.open).toHaveCount(0);
    await expect(tile.lineDiscuss).toHaveCount(0);

    await tile.lineClose.click();
    await tile.work.closeAsk.root.click({ position: { x: 3, y: 3 } });
    await tile.work.closeAsk.cancel.click();
    await expect(tile.work.closeAsk.root).toHaveCount(0);
    await expect(tile.lineClose).toBeFocused();
    await expect(page).toHaveURL(projectAddress(project));

    // The line's title under the layer drops the question alone.
    await tile.lineClose.click();
    await tile.lineTitle.click({ force: true });
    await expect(tile.work.closeAsk.root).toHaveCount(0);
    await expect(tile.lineClose).toBeFocused();
    await expect(page).toHaveURL(projectAddress(project));
  });
});
