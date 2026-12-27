/**
 * Stop and Resume on a work item (F67, F26.8): Stop's act ends the session where it is, the item
 * "Stopped · <time>" and waiting on you, Resume in the row under the line, Close beside it
 * (close.spec.ts), and the focus on Resume; Resume carries it on in the same item through the gate, the
 * focus on Stop's icon. A refusal shows as the API words it, and gives the focus back to the button
 * pressed (W7). A turn ended in error offers Resume too, its line the error. Where Stop stands and how
 * it asks, its words by whether a turn runs, which items offer Resume, that an archived project
 * disables it, and the focus where it was moved meanwhile or the act was made elsewhere, are
 * src/components/timeline/work-stop.browser.test.tsx's; the stop of a start under way, of a held start
 * and of a run halted at its turn's end, and each one's Resume,
 * backend/tests/services/session_start/test_session_start_stops.py's and test_session_start_resume.py's.
 */

import type { Locator } from '@playwright/test';
import type { FormTestEvent } from '@/lib/test/test-events';
import { test, expect } from '../support/fixtures';
import { makeUnique, waitTestEvent } from '../support/helpers';
import type { People } from '../support/people';
import type { Projects } from '../support/projects';

const ZONE = 'Europe/Amsterdam';
test.use({ timezoneId: ZONE });
const clock = (at: string) => new Intl.DateTimeFormat('en-GB', { hour: '2-digit', minute: '2-digit', timeZone: ZONE }).format(new Date(at));

const TITLE = 'Surveying the stylesheets';

interface Fixtures {
  people: People;
  projects: Projects;
}

/** A project, signed in as its member. */
async function setUp({ people, projects }: Fixtures) {
  const me = await people.signIn();
  const name = makeUnique('Stop');
  const project = await projects.make({ name, members: [me.handle!] });
  return { name, project };
}

/** A work item started in the project, once it runs. */
async function startIn(projects: Projects, project: string): Promise<string> {
  const work = await projects.startWork(project, { title: TITLE, brief: 'Survey the stylesheets.', cwd: '/work/Example' });
  await expect.poll(async () => (await projects.work(project, work)).state).toBe('running');
  return work;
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
  test('confirmed, stops the item where it is, “Stopped · <time>” waiting on you; Resume carries it on in the same item', { tag: ['@core', '@wire'] }, async ({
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
});

test.describe('Resume', () => {
  test('refused while the stopped turn is still ending, shows the API’s words and stays offered', { tag: '@wire' }, async ({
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
    await expect(item.resume).toBeFocused();
    await expect(item.line).toHaveAttribute('data-state', 'stopped');

    // The turn ends while the worker is still unreachable: the Stop's interrupt, retried, ends it
    // once the worker answers.
    await controller.finish(environment, 'claude-1', 'interrupted');
    await controller.unreachable(environment, false);
    await turnEnded(projects, work);
    await item.resume.click();
    await expect.poll(async () => (await projects.work(project, work)).state).toBe('running');

    // A turn ended in error offers it too, the line saying why.
    await controller.finish(environment, 'claude-1', 'error', 'The model is overloaded.');
    await expect(item.line).toHaveText('Failed · The model is overloaded.');
    await expect(item.resume).toBeEnabled();
  });
});
