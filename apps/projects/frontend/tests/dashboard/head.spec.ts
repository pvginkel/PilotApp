/**
 * The view's card's head on the page (F163.1 to F163.3, F163.7): By's counts of values in scope, asked
 * as its list opens, a task's progress updates bringing each statement's (F154.6), once for a scope, a
 * walk asking nothing while it is open; a close and a reopen while they run taking the count under way,
 * kept with their tab, cancelled once no tab stands in their scope or the page goes, asked again as the
 * stream comes back up (F154.11); a star, the person's favorite in By's list or in Color's. A By and a
 * presentation picked are a new entry, Relative the entry in place, which asks nothing (F160.4). The
 * table is drawn from the answer of the By's rows, its CSV a file, and scrolls in a place of its own the
 * tab keeps apart from the rows' (F161.1). What the head, its two lists and the table draw, and Copy's
 * and CSV's text, are src/components/dashboard/card-head.browser.test.tsx's and
 * view-card.browser.test.tsx's. The figures are the tally's (`TALLY`), on two projects of the spec's own.
 */

import { readFile } from 'node:fs/promises';
import type { Locator, Page } from '@playwright/test';
import { test, expect } from '../support/fixtures';
import { TALLY, type Collection } from '../support/collection';
import { NONE_LEFT } from '../support/dashboard-bounds';
import { expectConsoleError, makeUnique } from '../support/helpers';
import { extractSseData, waitForSseEvent } from '../support/helpers/test-events';
import { dashboardAddress, type DashboardPage } from '../support/page-objects/dashboard-page';
import type { People } from '../support/people';
import { projectAddress, type Projects } from '../support/projects';
import { setDesktopViewport } from '../support/screen';

/** The tally loaded on two projects of the person's, and the chip that keeps them; `more()` loads it on two more of theirs, outside the chip. */
async function tally(people: People, projects: Projects, collection: Collection) {
  const me = await people.signIn();
  const recipeBox = await projects.make({ name: makeUnique('Recipes'), members: [me.handle!] });
  const bikeLog = await projects.make({ name: makeUnique('Bikes'), members: [me.handle!] });
  await collection.loadScenario('tally', { 'recipe-box': recipeBox, 'bike-log': bikeLog });
  return {
    recipeBox,
    chip: `c=project:${[recipeBox, bikeLog].sort().join(',')}`,
    more: async () => {
      const others = [await projects.make({ name: makeUnique('Pantry'), members: [me.handle!] }), await projects.make({ name: makeUnique('Rides'), members: [me.handle!] })];
      await collection.loadScenario('tally', { 'recipe-box': others[0], 'bike-log': others[1] });
    },
  };
}

const historyLength = (page: Page) => page.evaluate(() => history.length);

/** The state the address names, its tab's id read off. */
const stateOf = (page: Page) => decodeURIComponent(new URL(page.url()).hash.replace(/^#dash\/[^/=]+\//, ''));

/**
 * By's list once every entry it draws has its count: until then an entry of one value or none moves
 * behind "n hidden" as its count arrives, and the entries under it move up.
 */
const counted = (dashboard: DashboardPage, page: Page) =>
  expect(dashboard.listGroups('by').getByTestId('dashboard.by.entry').filter({ hasNot: page.getByTestId('dashboard.by.entry.count') })).toHaveCount(0);

/** The text of every heading of By's list, in its order. */
const headings = (dashboard: DashboardPage) => dashboard.listGroups('by').locator('.menu-head').allTextContents();

test.describe('By', () => {
  test('lists the parts and the attributes, each its count of values in scope as it comes, asked once for the scope, and those with one value or none behind "n hidden"', { tag: '@live' }, async ({
    page,
    people,
    projects,
    collection,
    shell,
    dashboard,
    testEvents,
    dashboardBounds,
  }) => {
    const { recipeBox, chip } = await tally(people, projects, collection);
    await shell.open(`${projectAddress(recipeBox)}${dashboardAddress(`t=all&by=project&m=cost.sum&${chip}`)}`);
    await expect(dashboard.rows).toHaveCount(2);
    const asked = dashboard.byCountsReads();
    await testEvents.clearEvents();
    // The engine holds By's counts after their first statement: the task stands between that statement's progress update and its end.
    await dashboardBounds.set({ hold: true });

    await dashboard.by.click();

    // Each progress update carries one statement's counts, drawn as it comes, the statements after it counting none yet.
    const update = await waitForSseEvent(page, { streamId: 'task', event: 'progress_update' });
    const counted = extractSseData<{ data: { counts: { dimension: string; count: number }[] } }>(update)!.data.counts;
    expect(counted).toEqual(expect.arrayContaining([{ dimension: 'project', count: 2 }, { dimension: 'call', count: TALLY.calls }]));
    await expect(dashboard.entry('by', 'Project').count).toHaveText('2');
    await expect(dashboard.entry('by', 'Call').count).toHaveText(String(TALLY.calls));
    const uncounted = await dashboard
      .listGroups('by')
      .getByTestId('dashboard.by.entry')
      .filter({ hasNot: page.getByTestId('dashboard.by.entry.count') })
      .evaluateAll((entries) => entries.map((entry) => entry.getAttribute('data-key')));
    expect(uncounted.length).toBeGreaterThan(0);
    expect(uncounted.filter((key) => counted.some(({ dimension }) => dimension === key))).toEqual([]);
    await dashboardBounds.set({});
    await expect(dashboard.entry('by', 'Project').count).toHaveText('2');
    await expect(dashboard.entry('by', 'Pilot session').count).toHaveText('3');
    await expect(dashboard.entry('by', 'Pilot turn').count).toHaveText(String(TALLY.turns));
    await expect(dashboard.entry('by', 'Conversation').count).toHaveText('4');
    await expect(dashboard.entry('by', 'Call').count).toHaveText(String(TALLY.calls));
    await waitForSseEvent(page, { streamId: 'task', event: 'task_completed' });
    expect(asked()).toHaveLength(1);
    expect(await headings(dashboard)).toEqual(['Parts', 'Attributes']);
    await expect(dashboard.byMore).toHaveText(/^[1-9]\d* hidden$/);

    await page.keyboard.press('Escape');
    await expect(page.getByTestId('dashboard.by.pop')).toHaveCount(0);
    await dashboard.by.click();
    await expect(dashboard.entry('by', 'Call').count).toHaveText(String(TALLY.calls));
    // Opened again in the scope it counted, it asks nothing.
    expect(asked()).toHaveLength(1);
  });

  test('picked sets the view’s By, a new entry, letting go of its sort', { tag: ['@core', '@flow'] }, async ({ page, people, projects, collection, shell, dashboard }) => {
    const { recipeBox, chip } = await tally(people, projects, collection);
    await shell.open(`${projectAddress(recipeBox)}${dashboardAddress(`t=all&by=project&m=cost.sum&${chip}&col=none&o=asc,cost.sum`)}`);
    await expect(dashboard.rows).toHaveCount(2);
    const entries = await historyLength(page);

    await dashboard.by.click();
    await dashboard.entry('by', 'Pilot turn').pick.click();

    await expect(dashboard.labels).toHaveText(['Turn 1 · brief', 'Turn 1 · brief', 'Turn 2 · continuation', 'Turn 1 · person', 'Turn 2 · person']);
    await expect(dashboard.byWords).toHaveText('Pilot turn');
    await expect(dashboard.tab).toHaveText('Pilot turn');
    expect(stateOf(page)).toBe(`t=all&by=pturn&m=cost.sum&${chip}&col=none`);
    expect(await historyLength(page)).toBe(entries + 1);
    await expect(page.getByTestId('dashboard.by.pop')).toHaveCount(0);
  });

  test('takes a star, as Color does in its own list: a favorite rises to Favorites, kept for the person, and a second press puts it back; a color picked colors the view', { tag: '@persist' }, async ({
    page,
    people,
    projects,
    collection,
    shell,
    dashboard,
  }) => {
    const { recipeBox, chip } = await tally(people, projects, collection);
    await shell.open(`${projectAddress(recipeBox)}${dashboardAddress(`t=all&by=project&m=cost.sum&${chip}&col=none`)}`);
    const starred = () => page.waitForResponse((response) => new URL(response.url()).pathname === '/api/projects/ui/dashboard/favourites/dimensions' && response.ok());
    const favorites = (of: 'by' | 'color') => dashboard.listLabels(of, dashboard.listGroups(of).first());
    await dashboard.by.click();
    await counted(dashboard, page);
    for (const label of ['Model', 'Call']) {
      await dashboard.entry('by', label).item.hover();
      const kept = starred();
      await dashboard.entry('by', label).star.click();
      await kept;
    }
    await expect(favorites('by')).toHaveText(['Call', 'Model']);
    await page.keyboard.press('Escape');
    await dashboard.color.click();
    await dashboard.entry('color', 'Token kind').item.hover();
    const kept = starred();
    await dashboard.entry('color', 'Token kind').star.click();
    await kept;

    await page.reload();
    await dashboard.by.click();
    await counted(dashboard, page);
    await expect(favorites('by')).toHaveText(['Call', 'Model']);
    await dashboard.entry('by', 'Call').item.hover();
    await dashboard.entry('by', 'Call').star.click();
    await expect(favorites('by')).toHaveText(['Model']);
    await expect(dashboard.listLabels('by', dashboard.listGroups('by').nth(1))).toContainText(['Project', 'Pilot session', 'Pilot turn', 'Conversation', 'Call']);

    await page.keyboard.press('Escape');
    await dashboard.color.click();
    await expect(favorites('color')).toHaveText(['Token kind']);
    await dashboard.entry('color', 'Pilot session').pick.click();
    await expect(dashboard.legend.locator('.lbl')).toHaveText('Pilot session, by Cost');
    await expect(dashboard.colorWords).toHaveText('Pilot session');
    expect(stateOf(page)).toBe(`t=all&by=project&m=cost.sum&${chip}&col=psession`);
  });

  test('’s counts are not asked again by a walk while the list is open; its next opening asks them again', { tag: '@cache' }, async ({ page, people, projects, collection, shell, dashboard }) => {
    const { recipeBox, chip, more } = await tally(people, projects, collection);
    await shell.open(`${projectAddress(recipeBox)}${dashboardAddress(`t=all&by=project&m=cost.sum&${chip}`)}`);
    await expect(dashboard.rows).toHaveCount(2);
    const asked = dashboard.byCountsReads();
    const rowsAsked = dashboard.rowsReads();
    await dashboard.by.click();
    await expect(dashboard.entry('by', 'Call').count).toHaveText(String(TALLY.calls));
    expect(asked()).toHaveLength(1);

    await more();
    expect((await collection.walk()).announced).toBe(true);

    await expect.poll(() => rowsAsked().length).toBe(1);
    await expect(dashboard.entry('by', 'Call').count).toHaveText(String(TALLY.calls));
    expect(asked()).toHaveLength(1);

    await page.keyboard.press('Escape');
    await expect(page.getByTestId('dashboard.by.pop')).toHaveCount(0);
    await dashboard.by.click();
    await expect.poll(() => asked().length).toBe(2);
    await expect(dashboard.entry('by', 'Call').count).toHaveText(String(TALLY.calls));
  });

  test('’s list closed and opened again while its counts run takes the count under way, and a By picked asks nothing', { tag: '@cache' }, async ({
    page,
    people,
    projects,
    collection,
    shell,
    dashboard,
    dashboardBounds,
  }) => {
    const { recipeBox, chip } = await tally(people, projects, collection);
    await shell.open(`${projectAddress(recipeBox)}${dashboardAddress(`t=all&by=project&m=cost.sum&${chip}`)}`);
    await expect(dashboard.rows).toHaveCount(2);
    const asked = dashboard.byCountsReads();
    // The engine holds By's counts after their first statement.
    await dashboardBounds.set({ hold: true });
    await dashboard.by.click();
    await expect(dashboard.entry('by', 'Call').count).toHaveText(String(TALLY.calls));

    await page.keyboard.press('Escape');
    await expect(page.getByTestId('dashboard.by.pop')).toHaveCount(0);
    await dashboard.by.click();
    await expect(dashboard.entry('by', 'Call').count).toHaveText(String(TALLY.calls));
    await dashboardBounds.set({});

    await expect(dashboard.entry('by', 'Conversation').count).toHaveText('4');
    expect(asked()).toHaveLength(1);
    await dashboard.entry('by', 'Conversation').pick.click();
    await expect(dashboard.byWords).toHaveText('Conversation');
    await dashboard.by.click();
    await counted(dashboard, page);
    await expect(dashboard.entry('by', 'Pilot turn').count).toHaveText(String(TALLY.turns));
    expect(asked()).toHaveLength(1);
  });

  test('’s counts stay with their tab after the list closes, past the five minutes a query no one reads is kept for', { tag: '@cache' }, async ({
    page,
    people,
    projects,
    collection,
    shell,
    dashboard,
    dashboardBounds,
  }) => {
    await page.clock.install();
    const { recipeBox, chip } = await tally(people, projects, collection);
    await shell.open(`${projectAddress(recipeBox)}${dashboardAddress(`t=all&by=project&m=cost.sum&${chip}`)}`);
    await expect(dashboard.rows).toHaveCount(2);
    await dashboard.by.click();
    await expect(dashboard.entry('by', 'Conversation').count).toHaveText('4');
    await page.keyboard.press('Escape');
    await expect(page.getByTestId('dashboard.by.pop')).toHaveCount(0);

    // Past the five minutes, the engine refusing every read from then on.
    await page.clock.fastForward('06:00');
    await expectConsoleError(page, /409/);
    await dashboardBounds.set({ timeout_seconds: NONE_LEFT });
    await dashboard.by.click();

    await expect(dashboard.entry('by', 'Conversation').count).toHaveText('4');
    await expect(dashboard.entry('by', 'Call').count).toHaveText(String(TALLY.calls));
  });

  test('’s count under way is cancelled once no tab stands in its scope: the view moved out of it, or its tab closed', { tag: '@cache' }, async ({
    page,
    people,
    projects,
    collection,
    shell,
    dashboard,
    dashboardBounds,
  }) => {
    const { recipeBox, chip } = await tally(people, projects, collection);
    await shell.open(`${projectAddress(recipeBox)}${dashboardAddress(`t=all&by=project&m=cost.sum&${chip}`)}`);
    await expect(dashboard.rows).toHaveCount(2);
    const cancels = dashboard.cancels();
    // The engine holds By's counts after their first statement: each count stands under way.
    await dashboardBounds.set({ hold: true });

    // Its list closed, the count runs on; the view moved to another time, it is cancelled.
    let started = dashboard.byCountsStarted();
    await dashboard.by.click();
    const left = await started;
    await expect(dashboard.entry('by', 'Call').count).toHaveText(String(TALLY.calls));
    await page.keyboard.press('Escape');
    await expect(page.getByTestId('dashboard.by.pop')).toHaveCount(0);
    let cancelled = page.waitForResponse((response) => new URL(response.url()).pathname === `/api/projects/ui/tasks/${left}/cancel`);
    expect(cancels()).not.toContain(left);
    await dashboard.go(dashboardAddress(`t=qw&by=project&m=cost.sum&${chip}`));
    expect((await cancelled).status()).toBe(200);

    // Its tab closed, the count of the scope it stood in is cancelled.
    started = dashboard.byCountsStarted();
    await dashboard.by.click();
    const closed = await started;
    await page.keyboard.press('Escape');
    await expect(page.getByTestId('dashboard.by.pop')).toHaveCount(0);
    cancelled = page.waitForResponse((response) => new URL(response.url()).pathname === `/api/projects/ui/tasks/${closed}/cancel`);
    await dashboard.tabClose.click();
    expect((await cancelled).status()).toBe(200);
  });

  test('’s count under way is cancelled as the page goes away, whatever stream stands for the person’s other tabs', { tag: '@platform' }, async ({
    page,
    people,
    projects,
    collection,
    shell,
    dashboard,
    dashboardBounds,
  }) => {
    const { recipeBox, chip } = await tally(people, projects, collection);
    await shell.open(`${projectAddress(recipeBox)}${dashboardAddress(`t=all&by=project&m=cost.sum&${chip}`)}`);
    await expect(dashboard.rows).toHaveCount(2);
    await dashboardBounds.set({ hold: true });
    const started = dashboard.byCountsStarted();
    await dashboard.by.click();
    const task = await started;
    await expect(dashboard.entry('by', 'Call').count).toHaveText(String(TALLY.calls));
    const cancelled = page.waitForRequest((request) => new URL(request.url()).pathname === `/api/projects/ui/tasks/${task}/cancel`);

    await page.goto('about:blank');

    expect((await cancelled).method()).toBe('POST');
  });

  test('’s count under way as the stream comes back up is asked again on it, the list drawing every count', { tag: '@live' }, async ({
    page,
    people,
    projects,
    collection,
    shell,
    dashboard,
    dashboardBounds,
    deploymentSse,
    outage,
  }) => {
    const { recipeBox, chip } = await tally(people, projects, collection);
    await shell.open(`${projectAddress(recipeBox)}${dashboardAddress(`t=all&by=project&m=cost.sum&${chip}`)}`);
    await deploymentSse.ensureConnected();
    await expect(dashboard.rows).toHaveCount(2);
    const asked = dashboard.byCountsReads();
    await dashboardBounds.set({ hold: true });
    await dashboard.by.click();
    await expect(dashboard.entry('by', 'Call').count).toHaveText(String(TALLY.calls));

    // The stream's end cancels the count on the server, whose answer would never come.
    await outage.drop();
    await expect.poll(async () => (await deploymentSse.getStatus()).isConnected).toBe(false);
    await outage.end();
    await deploymentSse.ensureConnected();
    await expect.poll(() => asked().length).toBe(2);
    await dashboardBounds.set({});

    await expect(dashboard.entry('by', 'Conversation').count).toHaveText('4');
    await counted(dashboard, page);
    expect(asked()[1]).toBe(asked()[0]);
  });
});

test.describe('The table', () => {
  test('is the presentation’s other choice, a new entry each way, its CSV a file of every row; Relative over the rows is a look, the entry in place, asking nothing', { tag: '@flow' }, async ({
    page,
    people,
    projects,
    collection,
    shell,
    dashboard,
  }) => {
    const { recipeBox, chip } = await tally(people, projects, collection);
    await shell.open(`${projectAddress(recipeBox)}${dashboardAddress(`t=all&by=psession&m=cost.sum&${chip}&col=none`)}`);
    await expect(dashboard.values(dashboard.rows.first())).toHaveText(['$1.18 · 52%']);
    const entries = await historyLength(page);
    const [rows, forms] = [dashboard.rowsReads(), dashboard.addressReads()];

    await dashboard.relative.click();
    await expect(dashboard.values(dashboard.rows.first())).toHaveText(['1.4×']);
    expect(stateOf(page)).toBe(`t=all&by=psession&m=cost.sum&${chip}&col=none&rel=1`);
    await dashboard.relative.click();
    await expect(dashboard.values(dashboard.rows.first())).toHaveText(['$1.18 · 52%']);
    expect(await historyLength(page)).toBe(entries);
    expect([rows(), forms()]).toEqual([[], []]);

    await dashboard.tablePresentation.click();

    await expect(dashboard.tableRows).toHaveCount(3);
    await expect(dashboard.rows).toHaveCount(0);
    expect(stateOf(page)).toBe(`t=all&by=psession&p=table&m=cost.sum&${chip}&col=none`);
    expect(await historyLength(page)).toBe(entries + 1);
    await expect(dashboard.tab.locator('svg.lucide-table')).toHaveCount(1);
    await expect(dashboard.cells(dashboard.tableAll)).toHaveText(['$2.29', String(TALLY.calls), '100%']);
    await expect(dashboard.tableLabels).toHaveText(['#2 Tidy the ride notes', '#2 Sort the spices', 'Project chat']);
    await expect(dashboard.copy).toBeVisible();
    const download = page.waitForEvent('download');
    await dashboard.csv.click();
    const file = await download;
    expect(file.suggestedFilename()).toBe('dashboard-psession.csv');
    expect((await readFile((await file.path())!, 'utf8')).split('\n')).toHaveLength(5);

    await dashboard.rowsPresentation.click();
    await expect(dashboard.rows).toHaveCount(3);
    await expect(dashboard.table).toHaveCount(0);
    expect(await historyLength(page)).toBe(entries + 2);
  });

  test('and Rows each keep their own scroll: neither takes the other’s as the presentation changes, nor after a reload', { tag: '@persist' }, async ({ page, people, projects, collection, shell, dashboard }) => {
    await setDesktopViewport(page, { width: 1000, height: 560 });
    const { recipeBox, chip } = await tally(people, projects, collection);
    const measures = 'm=cost.sum&m=tokens.sum&m=misses.sum&m=ctx.max&m=calls.count&m=cost.median.call&m=r:overhead';
    await shell.open(`${projectAddress(recipeBox)}${dashboardAddress(`t=all&by=call&${measures}&${chip}&col=psession`)}`);
    await expect(dashboard.rows).toHaveCount(TALLY.calls);
    // Less than hides the card's head, which the click would scroll back to.
    await dashboard.main.evaluate((main) => (main.scrollTop = 40));
    await expect.poll(() => dashboard.keptScroll('t1')).toEqual({ main: 40, drawer: 0, table: { top: 0, left: 0 } });

    await dashboard.tablePresentation.click();
    await expect(dashboard.tableRows).toHaveCount(TALLY.calls);
    expect(await dashboard.tableScroll()).toEqual({ top: 0, left: 0 });
    expect(await dashboard.main.evaluate((main) => main.scrollHeight - main.clientHeight)).toBe(0);
    await dashboard.table.evaluate((wrap) => wrap.scrollTo(60, 90));
    await expect.poll(() => dashboard.keptScroll('t1')).toEqual({ main: 40, drawer: 0, table: { top: 90, left: 60 } });

    await dashboard.rowsPresentation.click();
    await expect(dashboard.rows).toHaveCount(TALLY.calls);
    await expect.poll(() => dashboard.scrollTop()).toBe(40);
    await dashboard.tablePresentation.click();
    await expect.poll(() => dashboard.tableScroll()).toEqual({ top: 90, left: 60 });

    await page.reload();
    await expect(dashboard.tableRows).toHaveCount(TALLY.calls);
    await expect.poll(() => dashboard.tableScroll()).toEqual({ top: 90, left: 60 });
    await dashboard.rowsPresentation.click();
    await expect.poll(() => dashboard.scrollTop()).toBe(40);
  });

  test('and Rows start at their top in another place, and stand where they were left as Back leads to the one before; a sort moves neither', { tag: '@flow' }, async ({ page, people, projects, collection, shell, dashboard }) => {
    await setDesktopViewport(page, { width: 1000, height: 420 });
    const { recipeBox, chip } = await tally(people, projects, collection);
    const view = `t=all&by=call&m=cost.sum&m=tokens.sum&${chip}&col=none`;
    // The recipe box's calls alone, enough of them that the scroll left would still stand.
    const narrower = view.replace(chip, `c=project:${recipeBox}`);
    await shell.open(`${projectAddress(recipeBox)}${dashboardAddress(view)}`);
    await expect(dashboard.rows).toHaveCount(TALLY.calls);
    await dashboard.settled();
    const left = 90;
    const room = (box: Locator) => box.evaluate((element) => element.scrollHeight - element.clientHeight);

    await dashboard.main.evaluate((main, to) => (main.scrollTop = to), left);
    await dashboard.go(dashboardAddress(`${view}&o=desc,tokens.sum`));
    await expect(dashboard.measure('Tokens').arrow).toHaveText('▼');
    expect(await dashboard.scrollTop()).toBe(left);
    await dashboard.go(dashboardAddress(narrower));
    await expect(dashboard.rows).not.toHaveCount(TALLY.calls);
    await expect.poll(() => dashboard.scrollTop()).toBe(0);
    expect(await room(dashboard.main)).toBeGreaterThan(left);
    await page.goBack();
    await expect(dashboard.rows).toHaveCount(TALLY.calls);
    await expect.poll(() => dashboard.scrollTop()).toBe(left);

    await dashboard.go(dashboardAddress(`${view}&p=table`));
    await expect(dashboard.tableRows).toHaveCount(TALLY.calls);
    await dashboard.table.evaluate((wrap, to) => (wrap.scrollTop = to), left);
    await dashboard.go(dashboardAddress(`${narrower}&p=table`));
    await expect(dashboard.tableRows).not.toHaveCount(TALLY.calls);
    await expect.poll(() => dashboard.tableScroll()).toEqual({ top: 0, left: 0 });
    expect(await room(dashboard.table)).toBeGreaterThan(left);
  });
});
