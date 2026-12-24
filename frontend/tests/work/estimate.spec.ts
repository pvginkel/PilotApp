/**
 * The time a running work item still takes, as its badge (F156.7, F156.8): a clock and the time
 * left as the server rounds it, "20 min", "1 h", "3 h", with no tilde, alone after a running work
 * item's time and right after the project's name in its head, never on the top bar; at rest with no
 * row to show it opens nothing. What it draws of an estimate, longer than usual among it, and the
 * figures it opens are src/components/shared/eta-badge.browser.test.tsx's. A step's move reaches the work item's badge through the live event,
 * with no read of the timeline, and the head's follows it; nothing shows, and nothing in its place,
 * where the server gives no estimate, or once the work item stops. While a badge shows, the page
 * reads the estimates again each minute. A work item's badge stands in its head's row after the
 * running time, 4 px further from it; where the row would cut it, it stands on a line of its own
 * under it, on a phone as off one, where "Work" gives way first if that alone keeps it in the row.
 * On a phone the head's badge stands after the name in its one line, the figures span the page
 * under the head and under a work item's badge, and the Plan tab shows none.
 *
 * Each test's steps are of a kind of its own: a kind's timings count across every project, and a
 * worker's specs share one database.
 */

import type { Locator, Page } from '@playwright/test';
import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';
import type { People } from '../support/people';
import type { ProgressStep, Projects } from '../support/projects';
import { PHONE_ZOOM } from '../support/screen';
import type { etaPopParts } from '../support/page-objects/timeline-page';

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
  /** The steps that went done before the one that runs, and the seconds each took. */
  past?: number;
  seconds?: number;
  /** The steps not begun after it. */
  ahead?: number;
  /** What every step's code begins with: a second list of one work item names its steps anew, a code keeping its state and its one timing. */
  tag?: string;
}

/** The list of a run under way: `past` done steps, the one that runs, `ahead` not begun. */
function listOf({ kind, past = 5, seconds = 600, ahead = 0, tag = '' }: Published): ProgressStep[] {
  return [
    ...Array.from({ length: past }, (_, number) => step(`${tag}past-${number + 1}`, kind, { state: 'done', duration: seconds })),
    step(`${tag}running`, kind, { state: 'active' }),
    ...Array.from({ length: ahead }, (_, number) => step(`${tag}ahead-${number + 1}`, kind)),
  ];
}

/**
 * Publishes the work item's list as a run does, every step listed ahead: first all of them not
 * begun, then in the states `list` gives them.
 */
async function publishList(projects: Projects, work: string, list: ProgressStep[]): Promise<void> {
  await projects.setProgress(
    work,
    list.map(({ code, label, kind }) => ({ code, label, kind })),
  );
  await projects.setProgress(work, list);
}

/** `publishList` of `listOf`: the past steps done in `seconds` each, which leaves the kind their timings, and one running. */
const publish = (projects: Projects, work: string, published: Published) => publishList(projects, work, listOf(published));

type EtaPop = ReturnType<typeof etaPopParts>;

/** A row of the figures as its cells read: its name, *So far*, *Normal* and *Slow*. */
const cells = (row: Locator) => row.locator('th, td');

const box = async (locator: Locator) => (await locator.boundingBox())!;
// eslint-disable-next-line no-restricted-properties -- the page's clock, a real timestamp
const pageNow = (page: Page) => page.evaluate(() => Date.now());
const OUTRUN = /^It has run \d+ min, longer than such work usually takes: it may be stuck\.$/;
const outrunOf = (title: string) => new RegExp(`^${title} has run \\d+ min, longer than such work usually takes: it may be stuck\\.$`);

test.describe('The time a running work item still takes', () => {
  test('shows after the running time as a clock and the time left, alone, with no tilde, and right after the project’s name, never on the top bar; at rest with no row to show it has no hover and no press; it moves with the list through the live event alone, and goes once the work item stops', { tag: '@core' }, async ({
    page,
    people,
    projects,
    timeline,
    projectHead,
    shell,
    deploymentSse,
  }) => {
    const { project, work } = await running({ people, projects });
    const kind = makeUnique('code-writer');
    // A window wide enough for the work item's head to hold the badge in its row.
    await page.setViewportSize(WIDE);
    await timeline.open(project);
    await deploymentSse.ensureConnected();
    const item = timeline.item(work);
    await expect(item.work.running).toBeVisible();
    await expect(item.work.eta).toHaveCount(0);
    await expect(projectHead.eta).toHaveCount(0);
    let reads = 0;
    page.on('request', (request) => {
      if (request.url().includes(`/api/projects/${project}/timeline`)) reads += 1;
    });

    // Fewer than five timings of the kind: no estimate, and nothing in its place.
    await publish(projects, work, { kind, past: 4, ahead: 1 });
    await expect(item.work.progress).toBeVisible();
    await expect(item.work.eta).toHaveCount(0);

    // The fifth, with no step running: the two not begun at ten minutes each, and no row to show,
    // the kind having had no timing when the run began.
    await projects.setProgress(work, [
      ...listOf({ kind, past: 4 }).slice(0, 4),
      step('running', kind, { state: 'done', duration: 600 }),
      step('ahead-1', kind),
      step('ahead-2', kind),
    ]);
    await expect(item.work.eta).toHaveText('20 min');
    await expect(item.work.eta).toHaveAttribute('role', 'img');
    await expect(item.work.eta).toHaveAccessibleName('20 min left');
    await expect(item.work.eta.locator('svg')).toHaveClass(/lucide-clock/);
    await expect(item.work.eta.locator('svg')).not.toHaveClass(/lucide-clock-alert/);
    await expect(item.work.eta).not.toHaveClass(/long/);
    await expect(projectHead.eta).toHaveText('20 min');
    await expect(projectHead.eta).toHaveAttribute('role', 'img');
    await expect(shell.topBar.locator('.eta-badge')).toHaveCount(0);

    // After the running time, in the head's row, before Session log, nothing after it.
    const [head, time, eta, log] = await Promise.all([item.head, item.work.running, item.work.eta, item.work.sessionLog].map(box));
    expect(head.height).toBeLessThan(40);
    expect(eta.x).toBeGreaterThanOrEqual(time.x + time.width);
    expect(log.x).toBeGreaterThanOrEqual(eta.x + eta.width);
    expect(await item.work.eta.evaluate((badge) => badge.closest('.work-eta')!.childElementCount)).toBe(1);
    expect(eta.height).toBe(22);
    // In the project's head, right after its name.
    expect(await projectHead.name.evaluate((name) => name.nextElementSibling!.querySelector('[data-testid="project.eta"]') !== null)).toBe(true);
    expect((await box(projectHead.eta)).height).toBe(22);

    // No row to show: nothing opens, on hover or on a press.
    await item.work.eta.hover();
    await expect(item.work.etaPop.root).toHaveCount(0);
    await item.work.eta.click();
    await expect(item.work.etaPop.root).toHaveCount(0);
    await projectHead.eta.hover();
    await expect(projectHead.etaPop.root).toHaveCount(0);

    // To 89 minutes an hour, from 90 the nearest hour.
    const more = (ahead: number) => [
      ...listOf({ kind, past: 4 }).slice(0, 4),
      step('running', kind, { state: 'done' }),
      step('ahead-1', kind, { state: 'active' }),
      ...Array.from({ length: ahead }, (_, number) => step(`ahead-${number + 2}`, kind)),
    ];
    await projects.setProgress(work, more(5));
    await expect(item.work.eta).toHaveText('1 h');
    await expect(projectHead.eta).toHaveText('1 h');
    await projects.setProgress(work, more(17));
    await expect(item.work.eta).toHaveText('3 h');
    await expect(item.work.eta).toHaveAccessibleName('3 h left');
    await expect(projectHead.eta).toHaveText('3 h');
    expect(reads).toBe(0);

    // Stopped, it runs no more: no badge, and nothing in its place.
    await projects.stop(work);
    await expect(item.work.resume).toBeVisible();
    await expect(item.work.eta).toHaveCount(0);
    await expect(projectHead.eta).toHaveCount(0);
  });

  test('is read again each minute while it shows, by the page’s clock, with no event and no read of the timeline or the head', async ({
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
    const reads = ['', '/timeline', '/estimates'].map((under) => `/api/projects/${project}${under}`);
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
    expect(read).toEqual([`/api/projects/${project}/estimates`]);
  });

  test('stands on a line of its own under the head where its row would cut it, the row as it was, and back in the row once it holds it', async ({
    page,
    people,
    projects,
    timeline,
    deploymentSse,
  }) => {
    const { project, work } = await running({ people, projects });
    const kind = makeUnique('code-writer');
    await page.setViewportSize(WIDE);
    await timeline.open(project);
    await deploymentSse.ensureConnected();
    const item = timeline.item(work);
    await publish(projects, work, { kind });
    await expect(item.work.eta).toHaveText('10 min');

    // A wide head holds it in its row.
    const row = await box(item.kind);
    expect((await box(item.head)).height).toBe(row.height);
    expect((await box(item.work.eta)).y).toBeLessThan(row.y + row.height);

    // A head too narrow for it: under the row, from its left; the link icon, Discuss, Session log and Stop stay in the row, at its end.
    await page.setViewportSize({ width: 1280, height: 800 });
    await item.head.hover();
    await expect.poll(async () => (await box(item.head)).height).toBe(2 * row.height);
    const [head, first, eta, link, discuss, log, stop] = await Promise.all(
      [item.head, item.kind, item.work.eta, item.link, item.discuss, item.work.sessionLog, item.work.stop].map(box),
    );
    expect(eta.y).toBeGreaterThanOrEqual(first.y + first.height);
    expect(eta.x).toBeCloseTo(head.x, 0);
    for (const button of [link, discuss, log, stop]) expect(button.y).toBeLessThan(first.y + first.height);
    expect(stop.x + stop.width).toBeCloseTo(head.x + head.width, 0);

    // Wide again, it is back in the row, 4px past the head's gap from the running time, which stands
    // 4px from its dot.
    await page.setViewportSize(WIDE);
    await expect.poll(async () => (await box(item.head)).height).toBe(row.height);
    const [dot, time, inRow] = await Promise.all([item.work.live.locator('.pulse'), item.work.running, item.work.eta].map(box));
    expect(inRow.y).toBeLessThan(row.y + row.height);
    expect(time.x - (dot.x + dot.width)).toBeCloseTo(4, 0);
    expect(inRow.x - (time.x + time.width)).toBeCloseTo(8 + 4, 0);
  });
});

test.describe('The time a running work item still takes, on a phone', () => {
  test.use({ viewport: PHONE, hasTouch: true });

  test('stands after the name in the head’s one line, and alone on a work item; its figures open on a press, the head’s and a work item’s spanning the page under the badge, the table whole in them, a long label wrapping; the Plan tab shows none', async ({
    people,
    projects,
    timeline,
    projectHead,
    phoneTabs,
    deploymentSse,
  }) => {
    const kind = makeUnique('code-writer');
    const { project, work } = await running({ people, projects }, [{ kind, seconds: 600 }]);
    await timeline.open(project);
    await deploymentSse.ensureConnected();
    const item = timeline.item(work);
    // Two steps running, one with a label as long as one word may be.
    const long = 'a-label-the-workflow-gives-at-length-to-the-step-it-runs-now';
    await publishList(projects, work, [
      ...listOf({ kind }).slice(0, 5),
      step('running', kind, { state: 'active', label: long }),
      step('beside', kind, { state: 'active' }),
      step('ahead-1', kind),
    ]);
    await expect(item.work.eta).toHaveText('30 min');
    await expect(projectHead.eta).toHaveText('30 min');

    // The head's one line: the badge after the name.
    const [bar, name, headEta] = await Promise.all([projectHead.root, projectHead.name, projectHead.eta].map(box));
    expect(bar.height).toBeCloseTo(52 * PHONE_ZOOM, 1);
    expect(headEta.x).toBeGreaterThanOrEqual(name.x + name.width);
    expect(headEta.y).toBeGreaterThan(bar.y);
    expect(headEta.y + headEta.height).toBeLessThan(bar.y + bar.height);
    expect(await projectHead.name.evaluate((heading) => heading.nextElementSibling!.querySelector('[data-testid="project.eta"]') !== null)).toBe(true);

    // A work item's: alone, with nothing after it.
    const eta = await box(item.work.eta);
    expect(await item.work.eta.evaluate((badge) => badge.closest('.work-eta')!.childElementCount)).toBe(1);

    // A press opens the head's: the page's width under the head, 8px of the page's in from each side,
    // the title first, the table whole within it, the long label wrapping in its row.
    await expect(projectHead.etaPop.root).toBeHidden();
    await projectHead.eta.tap();
    await expect(projectHead.etaPop.root).toBeVisible();
    await expect(projectHead.etaPop.title).toHaveText(TITLE);
    await expect(projectHead.etaPop.steps.locator('th')).toHaveText([long, 'Step beside']);
    await expect(cells(projectHead.etaPop.run)).toHaveText(['The run', /^5\d min$/, '1 h 20 min', '2 h 10 min']);
    const fits = async (pop: EtaPop) => {
      const [whole, table, kindCell] = await Promise.all([pop.root, pop.table, pop.steps.first().locator('th')].map(box));
      expect(Math.abs(whole.x - 8 * PHONE_ZOOM)).toBeLessThanOrEqual(1);
      expect(Math.abs(whole.x + whole.width - (PHONE.width - 8 * PHONE_ZOOM))).toBeLessThanOrEqual(1);
      expect(table.x).toBeGreaterThan(whole.x);
      expect(table.x + table.width).toBeLessThan(whole.x + whole.width);
      expect(kindCell.height).toBeGreaterThan(30);
      return whole;
    };
    const headPop = await fits(projectHead.etaPop);
    expect(headPop.y).toBeGreaterThanOrEqual(bar.y + bar.height);
    await projectHead.name.tap();
    await expect(projectHead.etaPop.root).toBeHidden();

    // A work item's spans the page under its badge too.
    await item.work.eta.tap();
    await expect(item.work.etaPop.root).toBeVisible();
    await expect(item.work.etaPop.title).toHaveCount(0);
    const itemPop = await fits(item.work.etaPop);
    expect(itemPop.y).toBeGreaterThanOrEqual(eta.y + eta.height);
    await projectHead.name.tap();
    await expect(item.work.etaPop.root).toBeHidden();

    // Longer than usual: the running step past every one of its kind, which took no time.
    const slow = makeUnique('gate-sweep');
    await publish(projects, work, { kind: slow, seconds: 0, tag: 'slow-' });
    await expect(item.work.eta).toHaveText('—');
    await expect(projectHead.eta).toHaveText('—');
    await projectHead.eta.tap();
    await expect(projectHead.etaPop.says).toBeVisible();
    await expect(projectHead.etaPop.says).toHaveText(outrunOf(TITLE));
    await projectHead.name.tap();
    await item.work.eta.tap();
    await expect(item.work.etaPop.says).toHaveText(OUTRUN);
    await projectHead.name.tap();
    await expect(item.work.etaPop.root).toBeHidden();

    // The Plan tab has no badge of its own.
    await projectHead.donut.tap();
    await expect(phoneTabs.plan.root).toBeVisible();
    await expect(phoneTabs.plan.root.locator('.eta-badge')).toHaveCount(0);
    await expect(projectHead.eta).toHaveText('—');
  });

  test('stands in a work item’s head’s row after the running time, 4 px past the head’s gap, the running time 4 px from its dot; “Work” gives way, its icon and its name to a screen reader staying, only where that keeps the badge in the row; where the row cuts it even so it takes a line of its own from the head’s left, “Work” back unless the row’s buttons still wrap', async ({
    page,
    people,
    projects,
    timeline,
    deploymentSse,
  }) => {
    const kind = makeUnique('code-writer');
    const { project, work } = await running({ people, projects }, [{ kind, seconds: 600 }]);
    await timeline.open(project);
    await deploymentSse.ensureConnected();
    const item = timeline.item(work);
    await publish(projects, work, { kind, ahead: 1 });
    await expect(item.work.eta).toHaveText('20 min');
    const word = item.kind.locator('.kind-label');
    /** Whether the badge stands in the head's row, and whether "Work" is drawn. */
    const placed = async () => {
      const [first, eta, label] = await Promise.all([item.kind, item.work.eta, word].map(box));
      return { row: eta.y < first.y + first.height, work: label.width > PHONE_ZOOM };
    };

    for (const [width, expected] of [
      [540, { row: true, work: true }],
      [412, { row: true, work: false }],
      [375, { row: false, work: true }],
      [320, { row: false, work: false }],
    ] as const) {
      await page.setViewportSize({ width, height: PHONE.height });
      await expect.poll(placed, { message: `at ${width}px` }).toEqual(expected);
      await expect(item.kind.locator('svg')).toBeVisible();
      await expect(item.kind).toHaveAccessibleName('Work');
      const [head, first, dot, time, eta] = await Promise.all([item.head, item.kind, item.work.live.locator('.pulse'), item.work.running, item.work.eta].map(box));
      expect(Math.abs(time.x - (dot.x + dot.width) - 4 * PHONE_ZOOM)).toBeLessThanOrEqual(0.5);
      if (expected.row) {
        // The head's gap, 4px on a phone this narrow, and the badge's own 4px.
        expect(Math.abs(eta.x - (time.x + time.width) - 8 * PHONE_ZOOM)).toBeLessThanOrEqual(0.5);
      } else {
        expect(eta.y).toBeGreaterThanOrEqual(first.y + first.height - 1);
        expect(Math.abs(eta.x - head.x)).toBeLessThanOrEqual(0.5);
      }
    }
  });
});
