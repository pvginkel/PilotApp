/**
 * A work item's progress (F145.2, F145.3, F145.4): the steps its run publishes, through
 * `set_progress` while its turn runs, shown in the row under its line as the progress button, the
 * plan's donut and the first active step's label, ", …" when more are active, else read as the
 * plan's step button reads. A change moves the button and its open popover, a step's why under it,
 * through the live event, with no read of the timeline's own; an emptied list takes the button away.
 * It shows on every open item that published a list, stopped, held, failed or halted at its turn's
 * end, beside Resume where it has one, goes with the row while Stop asks, and the done line never has
 * it. What the button and its popover draw of their steps, off a phone and on one, is
 * src/components/shared/steps-button.browser.test.tsx's.
 */

import type { Locator } from '@playwright/test';
import { rawTurn } from '../support/controller';
import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';
import type { People } from '../support/people';
import type { Projects } from '../support/projects';

type State = 'pending' | 'active' | 'done';

const step = (code: string, state?: State, why?: string) => ({ code, label: `Step ${code}`, state, ...(why === undefined ? {} : { why }) });

const HALT_FILE = '/work/.quota-limit-halt-requested';

interface Fixtures {
  people: People;
  projects: Projects;
}

/** A project, signed in as its member, and a work item running in it. */
async function running({ people, projects }: Fixtures, { paused = false } = {}): Promise<{ project: string; work: string }> {
  const me = await people.signIn();
  const project = await projects.make({ name: makeUnique('Progress'), members: [me.handle!], paused });
  const work = await projects.startWork(project, { title: 'Running slice 034', brief: 'Run the slice.', cwd: '/work/Example' });
  await expect.poll(async () => (await projects.work(project, work)).state).toBe('running');
  return { project, work };
}

/** The donut's parts, in order. */
async function ringParts(ring: Locator): Promise<(string | null)[]> {
  return ring.locator('circle').evaluateAll((circles) => circles.map((circle) => circle.getAttribute('class')));
}

/** The test ids of the row's buttons, in order. */
async function rowButtons(row: Locator): Promise<(string | null)[]> {
  return row.locator('button').evaluateAll((buttons) => buttons.map((button) => button.getAttribute('data-testid')));
}

/** Resolves once the relay has recorded the result that ends the item's stopped turn: Resume is refused until then. */
async function turnEnded(projects: Projects, work: string): Promise<void> {
  await expect.poll(async () => (await projects.records(work)).records.at(-1)?.kind).toBe('result');
}

test.describe('The progress button', () => {
  test('shows once the run publishes its steps, the plan’s donut and the first active step, “, …” when more are, else as the plan’s button reads, moved through the live event alone, and goes once the list is emptied', { tag: '@core' }, async ({
    page,
    people,
    projects,
    timeline,
    deploymentSse,
  }) => {
    const { project, work } = await running({ people, projects });
    await timeline.open(project);
    await deploymentSse.ensureConnected();
    const item = timeline.item(work).work;
    await expect(item.running).toBeVisible();
    await expect(item.row).toHaveCount(0);
    let reads = 0;
    page.on('request', (request) => {
      if (request.url().includes(`/api/projects/${project}/timeline`)) reads += 1;
    });

    expect(await projects.setProgress(work, [step('a', 'done'), step('b', 'active'), step('c')])).toEqual([
      { code: 'a', label: 'Step a', state: 'done', why: null },
      { code: 'b', label: 'Step b', state: 'active', why: null },
      { code: 'c', label: 'Step c', state: 'pending', why: null },
    ]);
    await expect(item.progress).toHaveText('Step b');
    await expect(item.row).toHaveText('Step b');
    await expect.poll(() => ringParts(item.progressRing)).toEqual(['done', 'now', 'rest']);
    await expect(item.progress).toHaveAttribute('title', '1 of 3 steps done · in progress: Step b');
    await expect(item.progress).toHaveAttribute('aria-expanded', 'false');

    // Its popover, open, moves with it, a step's why under the step.
    await item.progress.click();
    await expect(item.steps.items).toHaveText(['Step a', 'Step b', 'Step c']);
    const why = 'The review found the downgrade left the column';
    await projects.setProgress(work, [step('a', 'done'), step('b', 'done'), step('b-2', 'active', why)]);
    await expect(item.steps.items).toHaveText(['Step a', 'Step b', `Step b-2${why}`]);
    await expect(item.steps.whys).toHaveText([why]);
    await expect(item.progress).toHaveText('Step b-2');
    await item.progress.click();
    await expect(item.steps.root).toHaveCount(0);

    const cases: [ReturnType<typeof step>[], string, string[]][] = [
      [[step('a', 'done'), step('b', 'active'), step('c', 'active')], 'Step b, …', ['done', 'now']],
      [[step('a', 'pending'), step('b', 'pending')], 'Not started', ['rest']],
      [[step('a', 'done'), step('b', 'pending')], '1 of 2 done', ['done', 'rest']],
      [[step('a', 'done'), step('b', 'done')], 'All steps done', ['done']],
    ];
    for (const [steps, reading, parts] of cases) {
      await projects.setProgress(work, steps);
      await expect(item.progress).toHaveText(reading);
      await expect.poll(() => ringParts(item.progressRing)).toEqual(parts);
    }

    await projects.setProgress(work, []);
    await expect(item.progress).toHaveCount(0);
    await expect(item.row).toHaveCount(0);
    expect(reads).toBe(0);
  });

  test('stays in the row while Stop asks; stays on the stopped item beside Resume and Close, on its held start and on the run resumed', async ({
    people,
    projects,
    timeline,
    deploymentSse,
  }) => {
    const { project, work } = await running({ people, projects });
    await timeline.open(project);
    await deploymentSse.ensureConnected();
    const item = timeline.item(work).work;
    await projects.setProgress(work, [step('a', 'done'), step('b', 'active')]);
    await expect(item.progress).toHaveText('Step b');

    await item.stop.click();
    await expect(item.stopAsk.root).toBeVisible();
    await expect(item.progress).toHaveText('Step b');
    await item.stopAsk.cancel.click();
    await expect(item.progress).toHaveText('Step b');

    await item.stop.click();
    await item.stopAsk.yes.click();
    await expect(item.line).toHaveAttribute('data-state', 'stopped');
    await expect(item.resume).toBeVisible();
    expect(await rowButtons(item.row)).toEqual(['timeline.work.progress', 'timeline.work.resume', 'timeline.work.close']);

    await turnEnded(projects, work);
    await projects.transition(project, 'paused');
    await item.resume.click();
    await expect(item.line).toHaveAttribute('data-state', 'held');
    await expect(item.stop).toBeVisible();
    await expect(item.row).toHaveText('Step b');

    await projects.transition(project, 'resumed');
    await expect(item.running).toBeVisible();
    await expect(item.progress).toHaveText('Step b');
    expect((await projects.work(project, work)).progress).toEqual([
      { code: 'a', label: 'Step a', state: 'done', why: null },
      { code: 'b', label: 'Step b', state: 'active', why: null },
    ]);
  });

  test('stays on a turn ended in error, beside Resume and Close', async ({ people, projects, controller, timeline, deploymentSse }) => {
    const { project, work } = await running({ people, projects });
    const environment = await projects.environment(project, work);
    await timeline.open(project);
    await deploymentSse.ensureConnected();
    const item = timeline.item(work).work;
    await projects.setProgress(work, [step('a', 'active')]);
    await expect(item.progress).toHaveText('Step a');

    await controller.finish(environment.id, 'claude-1', 'error', 'The model is overloaded.');
    await expect(item.line).toHaveAttribute('data-state', 'failed');
    expect(await rowButtons(item.row)).toEqual(['timeline.work.progress', 'timeline.work.resume', 'timeline.work.close']);
    await expect(item.progress).toHaveText('Step a');
  });

  test('stays on a run halted at its turn’s end, alone in the row, and the done line has none', async ({
    people,
    projects,
    controller,
    timeline,
    deploymentSse,
  }) => {
    const { project, work } = await running({ people, projects });
    const environment = await projects.environment(project, work);
    await timeline.open(project);
    await deploymentSse.ensureConnected();
    const tile = timeline.item(work);
    const item = tile.work;
    // The turn's lines played: its conversation, which the nudge goes on.
    await controller.play(environment.id, 'claude-1', rawTurn('turn_text'));
    await projects.setProgress(work, [step('a', 'done'), step('b', 'active')]);
    await expect(item.progress).toHaveText('Step b');

    await controller.usage({ seven_day: 0.92, five_hour: 0.1 });
    await expect.poll(() => controller.fileText(environment.id, HALT_FILE)).toBe('');
    await controller.finish(environment.id, 'claude-1', 'success', 'halted: before step b');
    await expect(item.cue).toHaveText('Halted at the week’s limit');
    await expect(tile.root).toHaveAttribute('data-state', 'open');
    expect(await rowButtons(item.row)).toEqual(['timeline.work.progress']);
    await expect(item.progress).toHaveText('Step b');

    await controller.usage({ seven_day: 0.5, five_hour: 0.1 });
    await expect(item.running).toBeVisible();
    await expect(item.progress).toHaveText('Step b');
    await controller.finish(environment.id, 'claude-1');
    await expect(tile.root).toHaveAttribute('data-state', 'done');
    await expect(item.progress).toHaveCount(0);
    await expect(item.row).toHaveCount(0);
  });
});
