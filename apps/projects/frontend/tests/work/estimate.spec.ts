/**
 * The time a running work item still takes, as its badge (F156.7, F156.8), on the work item and after the
 * project's name in its head, never on the top bar. It comes with the list its run publishes, with the
 * server's figures; a step's move reaches the work item's badge through the live event, with no read of
 * the timeline, and the head's follows it; it stands under the item's head while the window is too
 * narrow for its row; nothing shows, and nothing in its place, where the server gives no estimate, or
 * once the work item stops. While a badge shows, the page reads the estimates again each minute. What
 * the badge draws of an estimate, longer than usual among it, and the figures it opens are
 * src/components/shared/eta-badge.browser.test.tsx's and eta-badge-rest.browser.test.tsx's; where it
 * stands in the item's head src/components/timeline/work-estimate.browser.test.tsx's, and on a phone
 * src/components/projects/phone-head-estimate.touch.test.tsx's.
 *
 * Each test's steps are of a kind of its own: a kind's timings count across every project, and a
 * worker's specs share one database.
 */

import type { Locator, Page } from '@playwright/test';
import { apiPath, isRequestTo } from '../support/api-routes';
import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';
import type { People } from '../support/people';
import type { ProgressStep, Projects } from '../support/projects';

const TITLE = 'Running slice 049';
const PHONE = { width: 390, height: 844 };
const WIDE = { width: 1800, height: 800 };
const MINUTE = 60_000;

interface Fixtures {
  people: People;
  projects: Projects;
}

/** A kind's timings, each `seconds` long, left before the run under test begins. */
interface Priced {
  kind: string;
  seconds: number;
}

/**
 * A project, signed in as its member, and a work item running in it; the kinds `priced` names
 * timed first by a work item of another project, so that the run's prices stand at its start.
 */
async function running({ people, projects }: Fixtures, priced: Priced[] = []): Promise<{ project: string; work: string }> {
  const me = await people.signIn();
  if (priced.length > 0) {
    const elsewhere = await projects.make({ name: makeUnique('Timed'), members: [me.handle!] });
    const timed = await projects.startWork(elsewhere, { title: 'Timed', brief: 'Time the kinds.', cwd: '/work/Example' });
    await expect.poll(async () => (await projects.work(elsewhere, timed)).state).toBe('running');
    const list = priced.flatMap(({ kind }, index) => Array.from({ length: 5 }, (_, number) => step(`timed-${index}-${number + 1}`, kind)));
    await projects.setProgress(timed, list);
    await projects.setProgress(
      timed,
      list.map((done) => ({ ...done, state: 'done', duration: priced.find(({ kind }) => kind === done.kind)!.seconds })),
    );
  }
  const project = await projects.make({ name: makeUnique('Estimate'), members: [me.handle!] });
  const work = await projects.startWork(project, { title: TITLE, brief: 'Run the slice.', cwd: '/work/Example' });
  await expect.poll(async () => (await projects.work(project, work)).state).toBe('running');
  return { project, work };
}

const step = (code: string, kind: string, more: Partial<ProgressStep> = {}): ProgressStep => ({ code, label: `Step ${code}`, kind, ...more });

interface Published {
  /** The kind of every step. */
  kind: string;
  /** The seconds each step that went done took. */
  seconds?: number;
  /** The steps not begun after it. */
  ahead?: number;
  /** What every step's code begins with: a second list of one work item names its steps anew, a code keeping its state and its one timing. */
  tag?: string;
}

/** The list of a run under way: five done steps, the one that runs, `ahead` not begun. */
function listOf({ kind, seconds = 600, ahead = 0, tag = '' }: Published): ProgressStep[] {
  return [
    ...Array.from({ length: 5 }, (_, number) => step(`${tag}past-${number + 1}`, kind, { state: 'done', duration: seconds })),
    step(`${tag}running`, kind, { state: 'active' }),
    ...Array.from({ length: ahead }, (_, number) => step(`${tag}ahead-${number + 1}`, kind)),
  ];
}

/**
 * Publishes the work item's list as a run does, every step listed ahead: first all of them not
 * begun, then in the states `listOf` gives them, the past steps done in `seconds` each, which leaves
 * the kind their timings, and one running.
 */
async function publish(projects: Projects, work: string, published: Published): Promise<void> {
  const list = listOf(published);
  await projects.setProgress(
    work,
    list.map(({ code, label, kind }) => ({ code, label, kind })),
  );
  await projects.setProgress(work, list);
}

/** A row of the figures as its cells read: its name, *So far*, *Normal* and *Slow*. */
const cells = (row: Locator) => row.locator('th, td');

// eslint-disable-next-line no-restricted-properties -- the page's clock, a real timestamp
const pageNow = (page: Page) => page.evaluate(() => Date.now());

test.describe('The time a running work item still takes', () => {
  test('comes with the run’s list on the work item and after the project’s name, never on the top bar, with the server’s figures; moves with the list through the live event alone, stands under the head where a narrower window cuts its row, and goes once the work item stops', { tag: ['@core', '@live'] }, async ({
    page,
    people,
    projects,
    timeline,
    projectHead,
    phoneTabs,
    shell,
    deploymentSse,
  }) => {
    const kind = makeUnique('code-writer');
    const { project, work } = await running({ people, projects }, [{ kind, seconds: 600 }]);
    // A window wide enough for the work item's head to hold the badge in its row.
    await page.setViewportSize(WIDE);
    await timeline.open(project);
    await deploymentSse.ensureConnected();
    const item = timeline.item(work);
    await expect(item.work.running).toBeVisible();
    await expect(item.work.eta).toHaveCount(0);
    await expect(projectHead.eta).toHaveCount(0);
    let reads = 0;
    const isRead = isRequestTo(`/api/projects/ui/projects/${project}/timeline`);
    page.on('request', (request) => {
      if (isRead(request)) reads += 1;
    });

    // The step that runs and one not begun, at ten minutes each.
    await publish(projects, work, { kind, ahead: 1 });
    await expect(item.work.eta).toHaveText('20 min');
    await expect(projectHead.eta).toHaveText('20 min');
    await expect(shell.topBar.locator('.eta-badge')).toHaveCount(0);
    // In the project's head, right after its name.
    expect(await projectHead.name.evaluate((name) => name.nextElementSibling!.querySelector('[data-testid="project.eta"]') !== null)).toBe(true);
    // The figures as the server gives them, in the head under the work item's title.
    await expect(projectHead.etaPop.title).toHaveText(TITLE);
    for (const { steps, run } of [projectHead.etaPop, item.work.etaPop]) {
      await expect(steps).toHaveCount(1);
      await expect(cells(steps)).toHaveText(['This step', /^\d min$/, '10 min', '10 min']);
      await expect(cells(run)).toHaveText(['The run', /^5\d min$/, '1 h 10 min', '1 h 50 min']);
    }

    await publish(projects, work, { kind, ahead: 5, tag: 'more-' });
    await expect(item.work.eta).toHaveText('1 h');
    await expect(projectHead.eta).toHaveText('1 h');
    expect(reads).toBe(0);

    // The window narrowed, the row would cut it: it stands under it, and is back in it once it holds it.
    const row = (await item.kind.boundingBox())!.height;
    const height = async () => (await item.head.boundingBox())!.height;
    expect(await height()).toBe(row);
    await page.setViewportSize({ width: 1280, height: 800 });
    await expect.poll(height).toBe(2 * row);
    await page.setViewportSize(WIDE);
    await expect.poll(height).toBe(row);

    // On a phone the head's one line has it too, moving with the list as it does off one, and the Plan tab none of its own.
    await page.setViewportSize(PHONE);
    await expect(projectHead.eta).toHaveText('1 h');
    await publish(projects, work, { kind, ahead: 2, tag: 'phone-' });
    await expect(item.work.eta).toHaveText('30 min');
    await expect(projectHead.eta).toHaveText('30 min');
    await projectHead.donut.click();
    await expect(phoneTabs.plan.root).toBeVisible();
    await expect(phoneTabs.plan.root.locator('.eta-badge')).toHaveCount(0);
    await page.setViewportSize(WIDE);

    // Stopped, it runs no more: no badge, and nothing in its place.
    await projects.stop(work);
    await expect(item.work.resume).toBeVisible();
    await expect(item.work.eta).toHaveCount(0);
    await expect(projectHead.eta).toHaveCount(0);
  });

  test('is read again each minute while it shows, by the page’s clock, with no event and no read of the timeline or the head', { tag: '@cache' }, async ({
    page,
    people,
    projects,
    timeline,
    projectHead,
    deploymentSse,
  }) => {
    const { project, work } = await running({ people, projects });
    const kind = makeUnique('code-writer');
    await page.clock.install();
    await timeline.open(project);
    await deploymentSse.ensureConnected();
    const item = timeline.item(work);
    // Every past step of the kind took five seconds: within them the step that runs has a time left.
    await publish(projects, work, { kind, seconds: 5 });
    await expect(item.work.eta).toHaveText('5 min');
    await expect(projectHead.eta).toHaveText('5 min');

    // Past them the server reads the step as longer than usual, and tells no page.
    await expect.poll(async () => (await projects.estimates(project)).estimate?.longer_than_usual).toBe('outrun');
    await expect(item.work.eta).toHaveText('5 min');
    const read: string[] = [];
    const reads = ['', '/timeline', '/estimates'].map((under) => apiPath(`/api/projects/ui/projects/${project}${under}`));
    page.on('request', (request) => {
      const path = new URL(request.url()).pathname;
      if (reads.includes(path)) read.push(path);
    });

    // The wall clock alone moves the minute on: the stream's silence watch reads the monotonic one,
    // and a stream opened again reads the timeline and the head.
    await page.clock.setSystemTime((await pageNow(page)) + MINUTE);
    await expect(item.work.eta).toHaveText('—');
    await expect(item.work.eta).toHaveClass(/long/);
    await expect(projectHead.eta).toHaveText('—');
    expect(read).toEqual([`/api/projects/ui/projects/${project}/estimates`]);
  });
});
