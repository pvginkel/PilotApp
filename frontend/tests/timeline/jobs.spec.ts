/**
 * Pilot's jobs on the items they follow from (F59.1), none a line of its own but the setup's: an
 * answer puts its job on its line, live, while it runs and once ended, its button opening its session
 * log, which still opens at its address reached cold. An opened document's head carries the job live,
 * failed with Retry among its forms, whose job then stands in its place, and a worker's run's session
 * log's head the job after its turn (F28.10): off a phone the job's log lies over the tab showing, or
 * takes the log's place; on a phone a document's running job takes a row under its head's lines, its
 * log a view pushed over the document's. How the job stands on a line, running, ended and failed,
 * what its Retry asks and where the focus goes are item-job.browser.test.tsx's,
 * job-retry.browser.test.tsx's and item.browser.test.tsx's, in an open card's head
 * item-head.browser.test.tsx's, in src/components/timeline; its place in a document's head and in a
 * phone's session log's overlay-head.browser.test.tsx's and session-log-sheet.browser.test.tsx's, in
 * src/components/overlay.
 */

import type { Locator, Page } from '@playwright/test';
import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';
import type { Projects } from '../support/projects';
import { documentAddress } from '../support/page-objects/overlay-page';
import { sessionLogAddress } from '../support/page-objects/session-log-page';

const QUESTION = '```question id=Q1\n```\n';
/** The job after an item of Pilot's is closed (backend/app/services/job_service.py). */
const NEXT = 'Deciding what is next';
const PHONE = { width: 390, height: 844 };

const box = async (locator: Locator) => (await locator.boundingBox())!;
const middle = (at: { y: number; height: number }) => at.y + at.height / 2;

/** The job a close of Pilot's question placed, once placed. */
async function jobIn(projects: Projects, project: string, besides: string[] = []): Promise<string> {
  const job = async () => (await projects.timeline(project)).items.find((item) => item.work?.pilots_own && !besides.includes(item.id))?.id;
  await expect.poll(job).toBeDefined();
  return (await job())!;
}

/** The colour the destructive words are drawn in, as the page computes it. */
const destructive = (page: Page) =>
  page.evaluate(() => {
    const probe = document.createElement('span');
    probe.style.color = 'hsl(var(--destructive-text))';
    document.body.append(probe);
    const colour = getComputedStyle(probe).color;
    probe.remove();
    return colour;
  });

test.describe('Pilot’s job on a line', () => {
  test('comes onto the line of an answer given in the page, live, while it runs and once ended, each opening its session log, which opens at its address reached cold too; never a line of its own', { tag: '@core' }, async ({
    page,
    people,
    projects,
    chats,
    controller,
    timeline,
    sessionLog,
    deploymentSse,
  }) => {
    const me = await people.signIn();
    const project = await projects.make({ name: makeUnique('On its line'), members: [me.handle!] });
    const started = await chats.opening(project);
    const question = await projects.place(project, { kind: 'question', title: 'Which lake?', text: QUESTION, by_pilot: true });
    await timeline.open(project);
    await deploymentSse.ensureConnected();
    const item = timeline.item(question);
    const job = item.job;

    await item.block.answerField.fill('Lake Como');
    await item.block.answerSend.click();
    await expect(item.root).toHaveAttribute('data-state', 'done');
    const session = await started();
    const jobId = await jobIn(projects, project);
    await expect(timeline.item(jobId).root).toHaveCount(0);
    await expect(job.root).toHaveAttribute('data-form', 'running');
    await expect(job.root).toHaveText(NEXT);
    await job.root.click();
    await expect(page).toHaveURL(sessionLogAddress(project, jobId));
    await expect(sessionLog.item).toHaveText(NEXT);
    await sessionLog.close.click();
    await expect(sessionLog.overlay).toHaveCount(0);

    await controller.finish(chats.store, session, 'success', 'Nothing is next.');
    await expect(job.root).toHaveAttribute('data-form', 'ended');
    await item.line.hover();
    await job.root.click();
    await expect(page).toHaveURL(sessionLogAddress(project, jobId));
    await expect(sessionLog.item).toHaveText(NEXT);

    // Its session log at its address, reached cold.
    await sessionLog.open(project, jobId);
    await expect(sessionLog.item).toHaveText(NEXT);
    await expect(sessionLog.tail).toHaveAttribute('data-mark', 'ended');
  });
});

/** A document of Pilot's, nothing in it to answer. */
const ROUTE = { kind: 'document', title: 'The route', text: 'We take the high road over the pass.\n', by_pilot: true } as const;

/** A document of Pilot's, sent, which places Pilot's job on it. */
async function sentDocument(projects: Projects, project: string): Promise<string> {
  const document = await projects.place(project, ROUTE);
  await projects.send(document);
  return document;
}

/** A worker's run started in the project, once it runs, and its environment. */
async function runningWork(projects: Projects, project: string): Promise<{ work: string; environment: string }> {
  const work = await projects.startWork(project, { title: 'Surveying the camp', brief: 'Survey the camp.', cwd: '/work/Example' });
  await expect.poll(async () => (await projects.work(project, work)).state).toBe('running');
  const { id: environment } = await projects.environment(project, work);
  return { work, environment };
}

test.describe('Pilot’s job in what opens', () => {
  test('follows the job live in an opened document’s head: running, failed with Retry, its session log saying why over the document’s tab, a Retry’s job in its place, the focus on it from the keyboard, then its ended mark, opening its session log', async ({
    page,
    people,
    projects,
    chats,
    controller,
    overlay,
    sessionLog,
    deploymentSse,
  }) => {
    const me = await people.signIn();
    const project = await projects.make({ name: makeUnique('Head job'), members: [me.handle!] });
    const started = await chats.opening(project);
    const document = await projects.place(project, ROUTE);
    await overlay.open(project, document);
    await deploymentSse.ensureConnected();
    const job = overlay.job;
    await expect(job.root).toHaveCount(0);

    await projects.send(document);
    const session = await started();
    const failedId = await jobIn(projects, project);
    await expect(job.root).toHaveAttribute('data-form', 'running');
    await expect(job.root).toHaveAttribute('href', sessionLogAddress(project, failedId));

    await controller.finish(chats.store, session, 'error', 'The model is overloaded.');
    await expect(job.root).toHaveAttribute('data-form', 'failed');
    await expect(job.root).toHaveText(`${NEXT} · Failed`);
    await expect(job.root).toHaveCSS('color', await destructive(page));
    await expect(job.pulse).toHaveCount(0);
    await expect(job.retry).toHaveText('Retry');
    await job.root.click();
    await expect(sessionLog.tail).toHaveAttribute('data-mark', 'failed');
    await expect(sessionLog.overlay).toContainText('The model is overloaded.');
    await sessionLog.close.click();
    await expect(page).toHaveURL(await projects.linkAt(documentAddress(project, document)));
    await expect(overlay.title).toHaveText('The route');

    const restarted = await chats.opening(project);
    await job.retry.press('Enter');
    await job.retryAsk.yes.press('Enter');
    const again = await restarted();
    const retryId = await jobIn(projects, project, [failedId]);
    await expect(job.root).toHaveAttribute('href', sessionLogAddress(project, retryId));
    await expect(job.root).toHaveAttribute('data-form', 'running');
    await expect(job.root).toBeFocused();
    await expect(job.retry).toHaveCount(0);

    await controller.finish(chats.store, again, 'success', 'Nothing is next.');
    await expect(job.root).toHaveAttribute('data-form', 'ended');
    await expect(job.root).toHaveAccessibleName(`Pilot’s job: ${NEXT}`);
    await expect(job.root.locator('svg')).toHaveCount(1);
    await job.root.click();
    await expect(page).toHaveURL(sessionLogAddress(project, retryId));
    await expect(sessionLog.tail).toHaveAttribute('data-mark', 'ended');
  });

  test('stands in a worker’s run’s session log’s head after its turn, before the cross and level with the title, live; its own log, which carries none, takes the popover’s place', async ({
    page,
    people,
    projects,
    chats,
    controller,
    sessionLog,
    deploymentSse,
  }) => {
    const me = await people.signIn();
    const project = await projects.make({ name: makeUnique('Log head job'), members: [me.handle!] });
    const started = await chats.opening(project);
    const { work, environment } = await runningWork(projects, project);
    await sessionLog.open(project, work);
    await deploymentSse.ensureConnected();
    const job = sessionLog.job;
    await expect(job.root).toHaveCount(0);

    await controller.finish(environment, 'claude-1');
    const session = await started();
    const jobId = await jobIn(projects, project);
    await expect(job.root).toHaveAttribute('data-form', 'running');
    await expect(job.root).toHaveText(NEXT);
    await expect(job.pulse).toBeVisible();
    const [title, button, close, place] = await Promise.all([box(sessionLog.title), box(job.root), box(sessionLog.close), box(sessionLog.overlay)]);
    expect(close.x).toBeGreaterThanOrEqual(button.x + button.width);
    expect(Math.abs(middle(button) - middle(title))).toBeLessThanOrEqual(1);

    await job.root.click();
    await expect(page).toHaveURL(sessionLogAddress(project, jobId));
    await expect(sessionLog.item).toHaveText(NEXT);
    await expect(job.root).toHaveCount(0);
    expect(await box(sessionLog.overlay)).toEqual(place);
    await controller.finish(chats.store, session, 'success', 'Nothing is next.');
    await expect(sessionLog.tail).toHaveAttribute('data-mark', 'ended');

    await sessionLog.open(project, work);
    await expect(job.root).toHaveAttribute('data-form', 'ended');
    await expect(job.root).toHaveAttribute('href', sessionLogAddress(project, jobId));
  });
});

test.describe('Pilot’s job in what opens on a phone', () => {
  test.use({ viewport: PHONE, hasTouch: true });

  test('running, takes a row of its own under a document view’s head’s lines, its dot level with the title, Undo and Discuss staying on the top line; its log a view pushed over the document’s, Back showing the document again; the head’s Undo withdraws the job', async ({
    page,
    people,
    projects,
    overlay,
    sessionLog,
  }) => {
    const me = await people.signIn();
    const project = await projects.make({ name: makeUnique('Phone head'), members: [me.handle!], paused: true });
    const document = await sentDocument(projects, project);
    const jobId = await jobIn(projects, project);
    await overlay.open(project, document);
    const job = overlay.job;

    await expect(job.root).toHaveAttribute('data-form', 'running');
    const [back, title, state, button, dot, undo, discuss] = await Promise.all(
      [overlay.back, overlay.title, overlay.state, job.root, job.pulse, overlay.undo, overlay.discuss].map(box),
    );
    expect(button.y).toBeGreaterThanOrEqual(Math.max(back.y + back.height, state.y + state.height) - 1);
    expect(Math.abs(dot.x - title.x)).toBeLessThanOrEqual(1);
    for (const each of [undo, discuss]) expect(each.y + each.height).toBeLessThanOrEqual(button.y);

    await job.root.tap();
    await expect(page).toHaveURL(sessionLogAddress(project, jobId));
    await expect(sessionLog.item).toHaveText(NEXT);
    await overlay.back.tap();
    await expect(page).toHaveURL(await projects.linkAt(documentAddress(project, document)));
    await expect(overlay.title).toHaveText('The route');
    await expect(job.root).toHaveAttribute('data-form', 'running');

    await overlay.undo.tap();
    await expect(overlay.send).toBeVisible();
    await expect(job.root).toHaveCount(0);
  });
});
