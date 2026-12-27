/**
 * A tab's status icon (F1.3, F141.1) and the pause (F141.2) on the record: a click asks first, and
 * the act pauses or resumes the project, the question dropped once the list is read again; the
 * running glyph pulses, a pause while work runs is pausing until its turn ends, and a work item
 * started while paused is held until the resume; an archived project's icon is its status alone. How
 * the icon reads and looks, its question, its keys and what only dismisses it are
 * src/components/projects/status-icon.browser.test.tsx's, a finger on it and beside it
 * status-icon.touch.test.tsx's.
 */

import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';
import type { People } from '../support/people';
import { projectAddress, type Projects } from '../support/projects';

const step = (id: string, status: 'pending' | 'in_progress' | 'done') => ({ id, title: `Step ${id}`, status });

interface Fixtures {
  people: People;
  projects: Projects;
}

/** A project, signed in as its member, with a work item running in the environment its start created. */
async function running({ people, projects }: Fixtures) {
  const me = await people.signIn();
  const name = makeUnique('Running');
  const project = await projects.make({ name, members: [me.handle!], tasks: [step('a', 'in_progress')] });
  const work = await projects.startWork(project, {
    title: 'Surveying the stylesheets',
    brief: 'Survey the stylesheets.',
    cwd: '/work/Example',
  });
  await expect.poll(async () => (await projects.work(project, work)).state).toBe('running');
  const { id: environment } = await projects.environment(project, work);
  return { name, project, environment, work };
}

test.describe('A tab’s status icon', () => {
  test('a click asks first; the act pauses, the question dropped and the focus back on the icon once the list is read again; a click asks Resume, its act resuming; the tab is not opened; an archived project’s is its status alone', { tag: ['@core', '@wire'] }, async ({
    page,
    people,
    projects,
    projectList,
  }) => {
    const me = await people.signIn();
    const shownId = await projects.make({ name: makeUnique('Shown'), members: [me.handle!] });
    const archived = makeUnique('Archived');
    await projects.make({ name: archived, members: [me.handle!], archived: true, paused: true });
    const name = makeUnique('Pause');
    const id = await projects.make({ name, members: [me.handle!], tasks: [step('a', 'pending')] });
    await projectList.open(shownId);
    const icon = projectList.statusIcon(name);
    const ask = projectList.pauseAsk;
    await expect(icon.root).toHaveAttribute('data-status', 'idle');

    await icon.root.click();
    await expect(ask.yes).toHaveText('Pause');
    expect((await projects.head(id)).status).toBe('idle');
    const paused = projectList.written(id, 'paused');
    await ask.yes.click();
    await paused;
    await expect(ask.root).toHaveCount(0);
    await expect(icon.root).toBeFocused();
    await expect(icon.root).toHaveAttribute('data-status', 'paused');
    await expect(icon.root).toHaveAttribute('aria-busy', 'false');
    await expect(page).toHaveURL(projectAddress(shownId));
    expect((await projects.head(id)).status).toBe('paused');

    await icon.root.click();
    await expect(ask.yes).toHaveText('Resume');
    const resumed = projectList.written(id, 'resumed');
    await ask.yes.click();
    await resumed;
    await expect(ask.root).toHaveCount(0);
    await expect(icon.root).toHaveAttribute('data-status', 'idle');
    await expect(page).toHaveURL(projectAddress(shownId));
    expect((await projects.head(id)).status).toBe('idle');

    await projectList.row('archived').root.click();
    const own = projectList.statusIcon(archived, projectList.view('archived').root).root;
    await expect(own).toHaveAttribute('role', 'img');
    await expect(own).toHaveAttribute('data-status', 'paused');
  });

  test('running, the glyph pulses; a pause is pausing until the turn ends, then paused; a resume while pausing cancels it', { tag: '@live' }, async ({
    page,
    people,
    projects,
    controller,
    projectList,
  }) => {
    const { name, project, environment } = await running({ people, projects });
    await projectList.open(project);
    const icon = projectList.statusIcon(name);
    await expect(icon.root).toHaveAttribute('data-status', 'running');
    await expect(icon.rest).toHaveAttribute('data-glyph', 'running');
    expect(await icon.rest.evaluate((element) => getComputedStyle(element).animationName)).toBe('live-pulse');

    const paused = projectList.written(project, 'paused');
    await icon.root.click();
    await projectList.pauseAsk.yes.click();
    await paused;
    await expect(icon.root).toHaveAttribute('data-status', 'pausing');
    await expect(icon.root).toHaveAttribute('aria-label', 'Pausing · Resume the project');

    const resumed = projectList.written(project, 'resumed');
    await icon.root.click();
    await expect(projectList.pauseAsk.yes).toHaveText('Resume');
    await projectList.pauseAsk.yes.click();
    await resumed;
    await expect(icon.root).toHaveAttribute('data-status', 'running');

    const pausedAgain = projectList.written(project, 'paused');
    await icon.root.click();
    await projectList.pauseAsk.yes.click();
    await pausedAgain;
    await expect(icon.root).toHaveAttribute('data-status', 'pausing');
    // The turn runs to its end; the tab follows without a read of its own.
    await page.mouse.move(0, 0);
    await controller.finish(environment, 'claude-1');
    await expect(icon.root).toHaveAttribute('data-status', 'paused');
    await expect(icon.rest).toHaveAttribute('data-glyph', 'paused');
  });

  test('a work item started while paused is held, its line saying so, and runs once the icon resumes the project', { tag: '@live' }, async ({
    people,
    projects,
    projectList,
    timeline,
  }) => {
    const me = await people.signIn();
    const name = makeUnique('Held');
    const project = await projects.make({ name, members: [me.handle!] });
    await timeline.open(project);
    const icon = projectList.statusIcon(name);
    const paused = projectList.written(project, 'paused');
    await icon.root.click();
    await projectList.pauseAsk.yes.click();
    await paused;

    const work = await projects.startWork(project, {
      title: 'Surveying the stylesheets',
      brief: 'Survey the stylesheets.',
      cwd: '/work/Example',
    });
    const item = timeline.item(work).work;
    await expect(item.line).toHaveAttribute('data-state', 'held');
    await expect(item.cue).toHaveText('Paused');

    const resumed = projectList.written(project, 'resumed');
    await icon.root.click();
    await projectList.pauseAsk.yes.click();
    await resumed;
    await expect(item.line).toHaveAttribute('data-state', 'running');
    await expect(icon.root).toHaveAttribute('data-status', 'running');
  });
});
