/**
 * A work item's progress (F145.2, F145.3, F145.4): the steps its run publishes, through
 * `set_progress` while its turn runs, shown in the row under its line as the progress button. A
 * change moves the button and its open popover, a step's why under it, through the live event, with no
 * read of the timeline's own; an emptied list takes the button away, and a stopped item keeps it. How it
 * reads its steps, and that every open item has it and no done line, is
 * src/components/timeline/work-progress.browser.test.tsx's; what the button and its popover draw of
 * their steps, off a phone and on one, src/components/shared/steps-button.browser.test.tsx's.
 */

import { isRequestTo } from '../support/api-routes';
import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';

type State = 'pending' | 'active' | 'done';

const step = (code: string, state?: State, why?: string) => ({ code, label: `Step ${code}`, state, ...(why === undefined ? {} : { why }) });

test.describe('The progress button', () => {
  test('shows once the run publishes its steps and moves, its open popover with it, through the live event alone; goes once the list is emptied, and stays on the item once it is stopped', { tag: ['@core', '@live'] }, async ({
    page,
    people,
    projects,
    timeline,
    deploymentSse,
  }) => {
    const me = await people.signIn();
    const project = await projects.make({ name: makeUnique('Progress'), members: [me.handle!] });
    const work = await projects.startWork(project, { title: 'Running slice 034', brief: 'Run the slice.', cwd: '/work/Example' });
    await expect.poll(async () => (await projects.work(project, work)).state).toBe('running');
    await timeline.open(project);
    await deploymentSse.ensureConnected();
    const item = timeline.item(work).work;
    await expect(item.running).toBeVisible();
    await expect(item.row).toHaveCount(0);
    let reads = 0;
    const isRead = isRequestTo(`/api/projects/ui/projects/${project}/timeline`);
    page.on('request', (request) => {
      if (isRead(request)) reads += 1;
    });

    await projects.setProgress(work, [step('a', 'done'), step('b', 'active'), step('c')]);
    await expect(item.progress).toHaveText('Step b');

    // Its popover, open, moves with it, a step's why under the step.
    await item.progress.click();
    await expect(item.steps.items).toHaveText(['Step a', 'Step b', 'Step c']);
    const why = 'The review found the downgrade left the column';
    await projects.setProgress(work, [step('a', 'done'), step('b', 'done'), step('b-2', 'active', why)]);
    await expect(item.steps.items).toHaveText(['Step a', 'Step b', `Step b-2${why}`]);
    await expect(item.steps.whys).toHaveText([why]);
    await expect(item.progress).toHaveText('Step b-2');

    await projects.setProgress(work, []);
    await expect(item.progress).toHaveCount(0);
    await expect(item.row).toHaveCount(0);
    await projects.setProgress(work, [step('a', 'done'), step('b', 'active')]);
    await expect(item.progress).toHaveText('Step b');
    expect(reads).toBe(0);

    await projects.stop(work);
    await expect(item.resume).toBeVisible();
    await expect(item.progress).toHaveText('Step b');
  });
});
