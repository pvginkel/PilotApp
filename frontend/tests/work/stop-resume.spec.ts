/**
 * Stop and Resume on a work item (F67, F26.8): Stop, on an item that runs, starts or is held, an
 * icon in the item's head after Session log's, before Discuss, its square red, asks first in the
 * app's one question under it (F67.1; ask.browser.test.tsx), Esc, Cancel and Stop pressed again dismissing
 * it (UC, *Keys*); its act Stop, in the danger's colour, whose words, its tooltip, tell a running
 * item alone that its turn ends where it is, ends the session
 * where it is, the item "Stopped · <time>" and waiting on you, Resume in the row under the line,
 * Close beside it (close.spec.ts).
 * Resume, on a stopped item, a failed start or a turn ended in error, carries it on in the same
 * item through the gate, held while the project is paused, disabled while it is archived; a held
 * start stopped starts no more. A refusal shows as the API words it. A running item has no row.
 * Once this browser's Stop or Resume lands, the keyboard focus on the button that went is on
 * Resume, or on Stop's icon; one made elsewhere, or a focus moved meanwhile, moves no focus. A
 * refused act gives the focus back to the button pressed (W7).
 */

import type { Locator, Page } from '@playwright/test';
import type { FormTestEvent } from '@/lib/test/test-events';
import { test, expect } from '../support/fixtures';
import { expectConsoleError, makeUnique, waitTestEvent } from '../support/helpers';
import { slowNetwork } from '../support/network';
import type { People } from '../support/people';
import type { Projects } from '../support/projects';

const ZONE = 'Europe/Amsterdam';
test.use({ timezoneId: ZONE });
const clock = (at: string) => new Intl.DateTimeFormat('en-GB', { hour: '2-digit', minute: '2-digit', timeZone: ZONE }).format(new Date(at));

const TITLE = 'Surveying the stylesheets';
/** The words of Stop's act, its tooltip. */
const WORDS = 'Stop the session: its turn ends where it is; Resume sends it on';
/** The words of Stop's act on an item that runs no turn: one that starts, or is held. */
const WORDS_NO_TURN = 'Stop the session: Resume sends it on';

interface Fixtures {
  people: People;
  projects: Projects;
}

/** A project, signed in as its member. */
async function setUp({ people, projects }: Fixtures, { paused = false } = {}) {
  const me = await people.signIn();
  const name = makeUnique('Stop');
  const project = await projects.make({ name, members: [me.handle!], paused });
  return { name, project };
}

/** A work item started in the project, once its session reads `state`. */
async function startIn(projects: Projects, project: string, state = 'running', title = TITLE): Promise<string> {
  const work = await projects.startWork(project, { title, brief: 'Survey the stylesheets.', cwd: '/work/Example' });
  await expect.poll(async () => (await projects.work(project, work)).state).toBe(state);
  return work;
}

/** `--destructive-text` as the browser computes a colour: the session log's failed turn end's red. */
async function destructiveText(page: Page): Promise<string> {
  return page.evaluate(() => {
    const probe = document.createElement('span');
    probe.style.color = 'hsl(var(--destructive-text))';
    document.body.append(probe);
    const colour = getComputedStyle(probe).color;
    probe.remove();
    return colour;
  });
}

/** The test ids of the head's last five parts, in order, the pair's two buttons each a part. */
async function headEnd(head: Locator): Promise<(string | null)[]> {
  return (await head.locator(':scope > *, :scope > .pair > *').evaluateAll((parts) => parts.flatMap((part) => (part.matches('.pair') ? [] : [part.getAttribute('data-testid')])))).slice(-5);
}

/** The classes of the item body's parts, in order. */
async function bodyParts(item: Locator): Promise<string[]> {
  return item.locator('.item-body > *').evaluateAll((parts) => parts.map((part) => part.className));
}

/** Resolves once the relay has recorded the result that ends the item's stopped turn: Resume is refused until then. */
async function turnEnded(projects: Projects, work: string): Promise<void> {
  await expect.poll(async () => (await projects.records(work)).records.at(-1)?.kind).toBe('result');
}

test.describe('Stop', () => {
  test('is a red icon in the head after Session log’s, the item no row; asks first in the one question under it, its act Stop in the danger’s colour, Cancel taking the focus; Esc, Cancel and Stop pressed again dismiss the question, the focus back on Stop, and nothing stops', async ({
    people,
    projects,
    timeline,
    page,
  }) => {
    const { project } = await setUp({ people, projects });
    const work = await startIn(projects, project);
    await timeline.open(project);
    const tile = timeline.item(work);
    const item = tile.work;
    await expect(item.running).toBeVisible();
    expect(await headEnd(tile.head)).toEqual(['timeline.work.live', 'timeline.item.link', 'timeline.item.discuss', 'timeline.work.session-log', 'timeline.work.stop']);
    await expect(item.stop).toHaveText('');
    await expect(item.stop).toHaveAttribute('title', 'Stop');
    await expect(item.stop).toHaveAccessibleName('Stop');
    await expect(item.stop.locator('svg')).toHaveCSS('color', await destructiveText(page));
    await expect(item.sessionLog).toHaveText('');
    await expect(item.sessionLog).toHaveAttribute('title', 'Session log');
    await expect(item.sessionLog).toHaveAccessibleName('Session log');
    await expect(item.resume).toHaveCount(0);
    await expect(item.row).toHaveCount(0);

    await item.stop.click();
    await expect(item.stopAsk.root).toHaveText('StopCancel');
    await expect(item.stopAsk.yes).toHaveText('Stop');
    await expect(item.stopAsk.yes).toHaveAttribute('title', WORDS);
    await expect(item.stopAsk.yes).toHaveClass(/\bbtn-danger\b/);
    await expect(item.stopAsk.yes.locator('svg')).toHaveClass(/\blucide-square\b/);
    await expect(item.stopAsk.cancel).toHaveText('Cancel');
    await expect(item.stopAsk.cancel).toBeFocused();
    await expect(item.stop).toHaveAttribute('aria-expanded', 'true');
    // The question stands over the page, nothing of it in the tile.
    expect(await bodyParts(tile.root)).toEqual(['item-head', 'item-title', 'work-line']);
    await expect(item.sessionLog).toBeVisible();
    await expect(item.stop).toBeVisible();

    await page.keyboard.press('Escape');
    await expect(item.stopAsk.root).toHaveCount(0);
    await expect(item.stop).toBeFocused();
    await expect(item.stop).toHaveAttribute('aria-expanded', 'false');
    await expect(item.row).toHaveCount(0);

    await item.stop.click();
    await item.stopAsk.cancel.click();
    await expect(item.stopAsk.root).toHaveCount(0);
    await expect(item.stop).toBeFocused();

    // Stop pressed again, by the mouse, which the layer over the page takes, or by its key.
    await item.stop.click();
    await item.stop.click({ force: true });
    await expect(item.stopAsk.root).toHaveCount(0);
    await expect(item.stop).toBeFocused();
    await item.stop.press('Enter');
    await expect(item.stopAsk.cancel).toBeFocused();
    await item.stop.focus();
    await item.stop.press('Enter');
    await expect(item.stopAsk.root).toHaveCount(0);
    await expect(item.stop).toBeFocused();
    expect((await projects.work(project, work)).state).toBe('running');
  });

  test('confirmed, stops the item where it is, “Stopped · <time>” waiting on you; Resume carries it on in the same item', { tag: '@core' }, async ({
    people,
    projects,
    timeline,
    projectList,
    deploymentSse,
  }) => {
    const { name, project } = await setUp({ people, projects });
    const work = await startIn(projects, project);
    await timeline.open(project);
    await deploymentSse.ensureConnected();
    const tile = timeline.item(work);
    const item = tile.work;
    // A count of 0 before the list is read proves nothing.
    await expect(projectList.tab(name)).toBeVisible();
    await expect(projectList.badge(name)).toHaveCount(0);

    await item.stop.click();
    await item.stopAsk.yes.click();
    await expect(item.line).toHaveAttribute('data-state', 'stopped');
    const { stopped_at } = await projects.work(project, work);
    await expect(item.line).toHaveText(`Stopped · ${clock(stopped_at!)}`);
    await expect(item.stopAsk.root).toHaveCount(0);
    await expect(item.stop).toHaveCount(0);
    // Stopped, it can be closed for good too (close.spec.ts).
    await expect(item.row).toHaveText('ResumeClose');
    await expect(item.resume).toBeFocused();
    expect(await bodyParts(tile.root)).toEqual(['item-head', 'item-title', 'work-line ended', 'item-actions']);
    await expect(tile.head.getByTestId('timeline.work.session-log')).toBeVisible();
    await expect(projectList.badge(name)).toHaveText('1');

    await turnEnded(projects, work);
    await item.resume.click();
    await expect(item.resume).toHaveCount(0);
    await expect(item.row).toHaveCount(0);
    await expect(item.stop).toBeVisible();
    await expect(item.stop).toBeFocused();
    await expect(item.cue).toBeVisible();
    await expect.poll(async () => (await projects.work(project, work)).state).toBe('running');
    await expect(item.running).toBeVisible();
    await expect(timeline.items).toHaveCount(1);
    await expect(projectList.badge(name)).toHaveCount(0);
  });

  test('ends a start under way, the item “Stopped · <time>”; Resume starts it again', async ({
    people,
    projects,
    controller,
    timeline,
    deploymentSse,
  }) => {
    const { project } = await setUp({ people, projects });
    // The environment the start creates is held `provisioning`.
    await controller.settleCreates(null);
    const work = await startIn(projects, project, 'starting');
    const environment = await projects.environment(project, work);
    await timeline.open(project);
    await deploymentSse.ensureConnected();
    const item = timeline.item(work).work;
    await expect(item.cue).toHaveText(`Preparing ${environment.name}`);

    await item.stop.click();
    await expect(item.stopAsk.yes).toHaveAttribute('title', WORDS_NO_TURN);
    await item.stopAsk.yes.click();
    await expect(item.line).toHaveAttribute('data-state', 'stopped');
    const { stopped_at } = await projects.work(project, work);
    await expect(item.line).toHaveText(`Stopped · ${clock(stopped_at!)}`);
    await expect(item.stop).toHaveCount(0);

    // With no conversation to continue, the Resume is a fresh start: its environment is reset,
    // which settles as the environment's starts do.
    await controller.setStatus(environment.id, 'running');
    await controller.settleStarts(environment.id, 'running');
    await item.resume.click();
    await expect.poll(async () => (await projects.work(project, work)).state).toBe('running');
    await expect(item.running).toBeVisible();
    await expect(timeline.items).toHaveCount(1);
  });

  test('ends a held start, which starts no more once the project resumes; its Resume is held while paused, its line why', async ({
    people,
    projects,
    timeline,
    deploymentSse,
  }) => {
    const { project } = await setUp({ people, projects }, { paused: true });
    const work = await startIn(projects, project, 'held');
    await timeline.open(project);
    await deploymentSse.ensureConnected();
    const item = timeline.item(work).work;
    await expect(item.cue).toHaveText('Paused');

    await item.stop.click();
    await expect(item.stopAsk.yes).toHaveAttribute('title', WORDS_NO_TURN);
    await item.stopAsk.yes.click();
    await expect(item.line).toHaveAttribute('data-state', 'stopped');
    const { stopped_at } = await projects.work(project, work);
    await expect(item.line).toHaveText(`Stopped · ${clock(stopped_at!)}`);

    // The gate releases its held starts in the order they were asked: one asked later has run.
    await projects.transition(project, 'resumed');
    await startIn(projects, project, 'running', 'Renaming the badge');
    expect((await projects.work(project, work)).state).toBe('stopped');

    await projects.transition(project, 'paused');
    await item.resume.click();
    await expect(item.line).toHaveAttribute('data-state', 'held');
    await expect(item.cue).toHaveText('Paused');
    await expect(item.stop).toBeVisible();

    await projects.transition(project, 'resumed');
    await expect.poll(async () => (await projects.work(project, work)).state).toBe('running');
    await expect(item.running).toBeVisible();
  });
});

test.describe('The keyboard focus', () => {
  test('stays where the person moved it while this browser’s Stop and Resume were on their way', async ({
    page,
    people,
    projects,
    projectHead,
    timeline,
  }) => {
    const { project } = await setUp({ people, projects });
    const work = await startIn(projects, project);
    await timeline.open(project);
    const item = timeline.item(work).work;

    const restore = await slowNetwork(page, 1_000);
    await item.stop.click();
    await item.stopAsk.yes.click();
    await projectHead.menuButton.focus();
    await expect(item.resume).toBeVisible();
    await expect(projectHead.menuButton).toBeFocused();

    await restore();
    await turnEnded(projects, work);
    await item.resume.press('Enter');
    await expect(item.stop).toBeFocused();
  });

  test('goes back to the button a refused act was pressed on: the question’s Stop refused to a session without the editor role, and Resume refused while the stopped turn is still ending', async ({
    page,
    people,
    projects,
    controller,
    timeline,
    deploymentSse,
  }) => {
    const subject = makeUnique('subject');
    const me = await people.signIn({ subject });
    const project = await projects.make({ name: makeUnique('Stop'), members: [me.handle!] });
    const work = await startIn(projects, project);
    const { id: environment } = await projects.environment(project, work);
    await timeline.open(project);
    await deploymentSse.ensureConnected();
    const item = timeline.item(work).work;
    const refused = (form: string) => waitTestEvent<FormTestEvent>(page, 'form', (event) => event.formId === form && event.phase === 'error');

    // The browser's session now lacks the editor role, and the API refuses the Stop.
    await item.stop.click();
    await item.stopAsk.yes.focus();
    await expectConsoleError(page, /403/);
    await people.withoutRole({ subject });
    const stopRefused = refused('timeline.stop');
    await item.stopAsk.yes.press('Enter');
    await stopRefused;
    await expect(item.stopAsk.yes).toBeEnabled();
    await expect(item.stopAsk.yes).toBeFocused();
    await people.firstSignIn({ subject });
    expect((await projects.work(project, work)).state).toBe('running');

    // The interrupt meets the unreachable worker, so the stopped turn runs on.
    await controller.unreachable(environment);
    const stopLanded = waitTestEvent<FormTestEvent>(page, 'form', (event) => event.formId === 'timeline.stop' && event.phase === 'success');
    await item.stopAsk.yes.press('Enter');
    // Resume shows, and takes the focus, on the change’s event, which can come before the Stop’s
    // answer: until that answer the app’s one press that writes is held, and a press on Resume does nothing.
    await stopLanded;
    await expect(item.resume).toBeFocused();
    const resumeRefused = refused('timeline.resume');
    await item.resume.press('Enter');
    await resumeRefused;
    await expect(
      page.getByTestId('app-shell.toast.item').filter({ hasText: `Cannot resume ${TITLE} because its stopped turn is still ending` }),
    ).toBeVisible();
    await expect(item.resume).toBeEnabled();
    await expect(item.resume).toBeFocused();

    await controller.finish(environment, 'claude-1', 'interrupted');
    await controller.unreachable(environment, false);
    await turnEnded(projects, work);
  });

  test('moves nowhere when a Stop or a Resume made elsewhere swaps the two', async ({ page, people, projects, timeline, deploymentSse }) => {
    const { project } = await setUp({ people, projects });
    const work = await startIn(projects, project);
    await timeline.open(project);
    await deploymentSse.ensureConnected();
    const item = timeline.item(work).work;
    const onNothing = () => page.evaluate(() => document.activeElement === document.body);

    await item.stop.focus();
    await projects.stop(work);
    await expect(item.resume).toBeVisible();
    await expect(item.resume).not.toBeFocused();
    expect(await onNothing()).toBe(true);

    await turnEnded(projects, work);
    await item.resume.focus();
    await projects.resume(work);
    await expect(item.stop).toBeVisible();
    await expect(item.stop).not.toBeFocused();
    expect(await onNothing()).toBe(true);
  });
});

test.describe('Resume', () => {
  test('shows on a failed start and on a turn ended in error, and starts each again', async ({
    people,
    projects,
    controller,
    timeline,
    deploymentSse,
  }) => {
    const { project } = await setUp({ people, projects });
    // The node at its cap refuses the create: the start fails with no environment.
    await controller.capped();
    const refused = await startIn(projects, project, 'failed');
    await controller.capped(false);
    const erred = await startIn(projects, project, 'running', 'Renaming the badge');
    const other = await projects.environment(project, erred);
    await timeline.open(project);
    await deploymentSse.ensureConnected();

    const failed = timeline.item(refused).work;
    await expect(failed.line).toHaveText(/^Failed · /);
    await expect(failed.environment).toHaveCount(0);
    await expect(failed.stop).toHaveCount(0);
    await failed.resume.click();
    await expect(failed.resume).toHaveCount(0);
    await expect.poll(async () => (await projects.work(project, refused)).state).toBe('running');
    await expect(failed.running).toBeVisible();

    await controller.finish(other.id, 'claude-1', 'error', 'The model is overloaded.');
    const ended = timeline.item(erred).work;
    await expect(ended.line).toHaveText('Failed · The model is overloaded.');
    await ended.resume.click();
    await expect(ended.resume).toHaveCount(0);
    await expect.poll(async () => (await projects.work(project, erred)).state).toBe('running');
    await expect(ended.cue).toBeVisible();
  });

  test('refused while the stopped turn is still ending, shows the API’s words and stays offered', async ({
    people,
    projects,
    controller,
    timeline,
    page,
    deploymentSse,
  }) => {
    const { project } = await setUp({ people, projects });
    const work = await startIn(projects, project);
    const { id: environment } = await projects.environment(project, work);
    await timeline.open(project);
    await deploymentSse.ensureConnected();
    const item = timeline.item(work).work;

    // The interrupt meets the unreachable worker, so the stopped turn runs on.
    await controller.unreachable(environment);
    await item.stop.click();
    const stopLanded = waitTestEvent<FormTestEvent>(page, 'form', (event) => event.formId === 'timeline.stop' && event.phase === 'success');
    await item.stopAsk.yes.click();
    // The line reads stopped on the change’s event, which can come before the Stop’s answer: until
    // that answer the app’s one press that writes is held, and a press on Resume does nothing.
    await stopLanded;
    await expect(item.line).toHaveAttribute('data-state', 'stopped');

    await item.resume.click();
    await expect(
      page.getByTestId('app-shell.toast.item').filter({ hasText: `Cannot resume ${TITLE} because its stopped turn is still ending` }),
    ).toBeVisible();
    await expect(item.resume).toBeEnabled();
    await expect(item.line).toHaveAttribute('data-state', 'stopped');

    // The turn ends while the worker is still unreachable: the Stop's interrupt, retried, ends it
    // once the worker answers.
    await controller.finish(environment, 'claude-1', 'interrupted');
    await controller.unreachable(environment, false);
    await turnEnded(projects, work);
    await item.resume.click();
    await expect.poll(async () => (await projects.work(project, work)).state).toBe('running');
  });

  test('stands disabled on the item Archive stopped, as the head’s switch does, until Bring back', async ({
    people,
    projects,
    timeline,
    deploymentSse,
  }) => {
    const { project } = await setUp({ people, projects });
    const work = await startIn(projects, project);
    await timeline.open(project);
    await deploymentSse.ensureConnected();
    const item = timeline.item(work).work;

    await projects.transition(project, 'archived');
    await expect(item.line).toHaveAttribute('data-state', 'stopped');
    await expect(item.resume).toHaveText('Resume');
    await expect(item.resume).toBeDisabled();

    await projects.transition(project, 'brought_back');
    await expect(item.resume).toBeEnabled();
  });
});
