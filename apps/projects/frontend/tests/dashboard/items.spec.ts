/**
 * The items' drawer (F165.1) on the page: the items behind a row, or behind all of the view, as the server
 * lists them. It opens from a row's sign, from the All row, from a table's row and from the Items toggle,
 * and closes by the toggle, its cross and Esc, each in place of the entry, asking nothing but its list
 * (F160.6). The list is at the grain picked; an item opened lists its calls, an event the call that holds
 * it, with a way back to where the list was, nothing asked again; a sort is the page's alone; its scroll is
 * kept with the tab, its width in the browser; the walk's event reads it again in place, and a read refused
 * stands in the banner. How the drawer is drawn is items-drawer.browser.test.tsx's, its divider
 * drawer-divider.browser.test.tsx's, a row's sign rows-chart-signs.browser.test.tsx's, a table's rows
 * rows-table-items.browser.test.tsx's and the list's own rules items.test.ts's; the focus's ring on an item
 * is focus.spec.ts's. The figures are the tally's, on two projects of the spec's own.
 */

import type { Locator, Page } from '@playwright/test';
import { apiPath } from '../support/api-routes';
import { test, expect } from '../support/fixtures';
import type { Collection } from '../support/collection';
import { NONE_LEFT } from '../support/dashboard-bounds';
import { dragLine } from '../support/drag-line';
import { expectConsoleError, makeUnique } from '../support/helpers';
import { waitForSseEvent } from '../support/helpers/test-events';
import { PageFetches } from '../support/network';
import { dashboardAddress } from '../support/page-objects/dashboard-page';
import type { People } from '../support/people';
import { projectAddress, type Projects } from '../support/projects';
import { setDesktopViewport } from '../support/screen';

/** The tally loaded on two projects of the person's: the first's id and all their names, the first with the work item and the chat, the second with the job; the chip that keeps them; and a second load of it on two more, which the chip names too. */
async function tally(people: People, projects: Projects, collection: Collection) {
  const me = await people.signIn();
  const ids: string[] = [];
  const names = ['Recipes', 'Bikes', 'Pantry', 'Rides'].map((name) => makeUnique(name));
  for (const name of names) ids.push(await projects.make({ name, members: [me.handle!] }));
  await collection.loadScenario('tally', { 'recipe-box': ids[0], 'bike-log': ids[1] });
  const more = () => collection.loadScenario('tally', { 'recipe-box': ids[2], 'bike-log': ids[3] });
  return { recipes: ids[0], names, chip: `c=project:${[...ids].sort().join(',')}`, more };
}

const historyLength = (page: Page) => page.evaluate(() => history.length);

/** The state the address names, its tab's id read off. */
const stateOf = (page: Page) => decodeURIComponent(new URL(page.url()).hash.replace(/^#dash\/[^/=]+\//, ''));

const box = async (locator: Locator) => (await locator.boundingBox())!;

const ITEMS = '/api/projects/ui/dashboard/items';

/** The tally's conversations, the earliest first, and what each cost. */
const SPICES = 'Sort the spices';
const JARS = 'Explore · Find where the jars are counted';
const CHAT = 'Project chat';
const RIDES = 'Tidy the ride notes';
const COSTS = ['$0.85', '$0.01', '$0.25', '$1.18'];

test.describe('The items’ drawer', () => {
  test('opens from a row’s sign on the items behind the row, and from All on them all, the chart narrowed beside it; the toggle, the cross and Esc close it, each in place of the entry, asking the list alone; a table’s row opens it too, the row of none on its own', { tag: ['@core', '@wire'] }, async ({
    page,
    people,
    projects,
    collection,
    shell,
    dashboard,
  }) => {
    const { recipes, names, chip } = await tally(people, projects, collection);
    const state = `t=all&by=project&m=cost.sum&${chip}&col=none`;
    const fetches = new PageFetches(page);
    await shell.open(`${projectAddress(recipes)}${dashboardAddress(state)}`);
    await dashboard.settled();
    await fetches.landed();
    const [entries, reads, wide] = [await historyLength(page), dashboard.dashboardReads(), await box(dashboard.rowsChart)];
    const row = dashboard.row(names[0]);
    await expect(dashboard.drawer).toHaveCount(0);

    await row.hover();
    await dashboard.rowItems(row).click();

    await expect(dashboard.drawerTitle).toHaveText(`Items of Project ${names[0]}`);
    await expect(dashboard.drawerNames).toHaveText([SPICES, JARS, CHAT]);
    expect(await dashboard.drawerColumn('Cost')).toEqual(COSTS.slice(0, 3));
    expect(await dashboard.drawerColumn('Calls')).toEqual(['7', '3', '3']);
    expect(stateOf(page)).toBe(`${state}&d=items&sel=${recipes}`);
    expect((await box(dashboard.rowsChart)).width).toBeLessThan(wide.width / 2);

    await dashboard.all.click();
    await expect(dashboard.drawerNames).toHaveText([SPICES, JARS, CHAT, RIDES]);
    expect(stateOf(page)).toBe(`${state}&d=items`);

    await dashboard.items.click();
    await expect(dashboard.drawer).toHaveCount(0);
    expect(stateOf(page)).toBe(state);
    await expect.poll(async () => (await box(dashboard.rowsChart)).width).toBe(wide.width);
    await dashboard.items.click();
    await expect(dashboard.drawerNames).toHaveCount(4);
    await dashboard.drawerClose.click();
    await expect(dashboard.drawer).toHaveCount(0);

    // The toggle opens it on what it listed last.
    await row.hover();
    await dashboard.rowItems(row).click();
    await expect(dashboard.drawerNames).toHaveCount(3);
    await page.keyboard.press('Escape');
    await expect(dashboard.drawer).toHaveCount(0);
    await dashboard.items.click();
    await expect(dashboard.drawerNames).toHaveText([SPICES, JARS, CHAT]);

    await fetches.landed();
    expect(await historyLength(page)).toBe(entries);
    // The dev server mounts the drawer twice as it opens, its first read cancelled.
    expect([...new Set(reads())]).toEqual([`${ITEMS} t=all&by=project&m=cost.sum&${chip}&sel=${recipes}`, `${ITEMS} t=all&by=project&m=cost.sum&${chip}`]);
    await expect(dashboard.banner).toHaveCount(0);

    // By the unit of work a chat has none.
    await dashboard.go(dashboardAddress(`t=all&by=errand&p=table&m=cost.sum&${chip}&col=none`));
    await dashboard.tableRows.filter({ hasText: '(No Errand)' }).click();
    await expect(dashboard.drawerTitle).toHaveText('Items of Errand (No Errand)');
    await expect(dashboard.drawerItems).not.toHaveCount(0);
    expect(stateOf(page)).toMatch(/&d=items&sel=~$/);
  });
});

test.describe('The list', () => {
  test('is at the grain picked; an item opened lists its calls, and the way back leads to the list where it was, asking nothing again; an event’s row leads to the call that holds it, and opened by a link the row and the event are named by what the server calls them', { tag: '@wire' }, async ({
    page,
    people,
    projects,
    collection,
    shell,
    dashboard,
  }) => {
    const { recipes, names, chip } = await tally(people, projects, collection);
    const state = `t=all&by=project&m=cost.sum&${chip}&col=none&d=items`;
    await setDesktopViewport(page, { width: 1280, height: 420 });
    const fetches = new PageFetches(page);
    await shell.open(`${projectAddress(recipes)}${dashboardAddress(state)}`);
    await dashboard.settled();
    await expect(dashboard.drawerNames).toHaveText([SPICES, JARS, CHAT, RIDES]);
    await fetches.landed();
    const [entries, reads] = [await historyLength(page), dashboard.dashboardReads()];

    await dashboard.drawerGrain.selectOption({ label: 'Pilot turns' });
    await expect(dashboard.drawerNames).toHaveText(['Turn 1 · brief', 'Turn 1 · person', 'Turn 2 · person', 'Turn 1 · brief', 'Turn 2 · continuation']);
    await expect(dashboard.drawerCount).toHaveText('5 Pilot turns');
    expect(await dashboard.drawerColumn('Failed turns')).toEqual(['0', '0', '0', '0', '0']);
    expect(stateOf(page)).toBe(`${state}&ig=pturn`);
    await dashboard.drawerList.evaluate((list) => (list.scrollTop = 25));

    // Pressed low on the row, clear of the headings over its top: Playwright would else scroll the list to press it, and the list
    // keeps where that left it or not by which comes first, the frame that says so or the list's replacement.
    await dashboard.drawerItems.first().click({ position: { x: 20, y: 40 } });
    await expect(dashboard.drawerCount).toHaveText('8 calls in 2 conversations');
    await expect(dashboard.drawerTitle).toHaveText('Items of Project All › Pilot turn Turn 1 · brief');
    // A call's tokens stand by their kinds too, and a cache miss is said of the one that had it alone.
    expect((await dashboard.drawerColumn('Input'))[0]).toBe('1.3k');
    expect((await dashboard.drawerColumn('Cache miss')).filter((miss) => miss !== '')).toEqual(['Cache miss']);
    expect((await dashboard.drawerScroll()).top).toBe(0);

    await dashboard.drawerBack.click();
    await expect(dashboard.drawerCount).toHaveText('5 Pilot turns');
    await expect.poll(async () => (await dashboard.drawerScroll()).top).toBe(25);
    await fetches.landed();
    expect(await historyLength(page)).toBe(entries);
    expect([...new Set(reads().map((read) => read.split(' ')[0]))]).toEqual([ITEMS]);
    expect(reads()).toHaveLength(2);

    await dashboard.drawerGrain.selectOption('event');
    await expect(dashboard.drawerCount).toHaveText('4 events');
    expect(await dashboard.drawerColumn('Event kind')).toEqual(['Compaction', 'Cache miss', 'Cache miss', 'Wait past the cache\'s lifetime']);
    await dashboard.drawerItems.first().click();
    await expect(dashboard.drawerCount).toHaveText('1 call');
    await dashboard.go(dashboardAddress(stateOf(page).replace('&d=items', `&d=items&sel=${recipes}`)));
    await page.reload();
    await expect(dashboard.drawerTitle).toHaveText(`Items of Project ${names[0]} › Event Compaction`);
    await expect(dashboard.drawerNames).toHaveText(['Call 4']);
  });

  test('is sorted by a heading, asking nothing, for the page alone: held over another tab, gone after a reload', { tag: '@persist' }, async ({ page, people, projects, collection, shell, dashboard }) => {
    const { recipes, chip } = await tally(people, projects, collection);
    const state = `t=all&by=project&m=cost.sum&${chip}&col=none&d=items`;
    const fetches = new PageFetches(page);
    await shell.open(`${projectAddress(recipes)}${dashboardAddress(state)}`);
    await dashboard.settled();
    await expect(dashboard.drawerNames).toHaveText([SPICES, JARS, CHAT, RIDES]);
    await fetches.landed();
    const reads = dashboard.dashboardReads();

    await dashboard.drawerSort('Cost').click();
    await expect(dashboard.drawerNames).toHaveText([RIDES, SPICES, CHAT, JARS]);
    expect(reads()).toEqual([]);
    expect(stateOf(page)).toBe(state);

    await dashboard.newView.click();
    await dashboard.lineTabs.first().click();
    await expect(dashboard.drawerNames).toHaveText([RIDES, SPICES, CHAT, JARS]);
    await page.reload();
    await expect(dashboard.drawerNames).toHaveText([SPICES, JARS, CHAT, RIDES]);
  });

  test('that is refused stands in the banner with its Retry, the view drawn and the drawer saying so', { tag: '@wire' }, async ({ page, people, projects, collection, shell, dashboard, dashboardBounds }) => {
    const { recipes, names, chip } = await tally(people, projects, collection);
    await shell.open(`${projectAddress(recipes)}${dashboardAddress(`t=all&by=project&m=cost.sum&${chip}&col=none`)}`);
    await dashboard.settled();
    await expectConsoleError(page, /409/);
    await dashboardBounds.set({ timeout_seconds: NONE_LEFT });
    await dashboard.items.click();
    await expect(dashboard.bannerText).toContainText('time');
    await expect(dashboard.drawerList).toHaveText('The items did not load');
    await expect(dashboard.row(names[0])).toBeVisible();

    await dashboardBounds.set({});
    await dashboard.retry.click();
    await expect(dashboard.drawerNames).toHaveCount(4);
    await expect(dashboard.banner).toHaveCount(0);
  });

  test('comes back where it was scrolled to after another tab and, at the width the drawer was dragged to, after a reload, another list at its top; the walk’s event reads it again in place', { tag: '@persist' }, async ({
    page,
    people,
    projects,
    collection,
    shell,
    dashboard,
    deploymentSse,
  }) => {
    await setDesktopViewport(page, { width: 1280, height: 420 });
    const { recipes, names, chip, more } = await tally(people, projects, collection);
    const state = `t=all&by=project&m=cost.sum&${chip}&col=none&d=items&ig=call`;
    await shell.open(`${projectAddress(recipes)}${dashboardAddress(state, 'items')}`);
    await deploymentSse.ensureConnected();
    await expect(dashboard.drawerItems).toHaveCount(16);
    await dashboard.drawerList.evaluate((list) => list.scrollTo(300, 180));
    expect(await dashboard.drawerScroll()).toEqual({ top: 180, left: 300 });
    await expect.poll(() => dashboard.keptScroll('items')).toMatchObject({ drawer: 180 });

    await more();
    expect((await collection.walk()).announced).toBe(true);
    await waitForSseEvent(page, { streamId: 'collection_changed', phase: 'message', event: 'collection_changed' });
    await expect(dashboard.drawerItems).toHaveCount(32);
    expect(await dashboard.drawerScroll()).toEqual({ top: 180, left: 300 });

    // Out of sight the tab keeps its list; a reload brings back its place in it.
    await dashboard.newView.click();
    const reads = dashboard.dashboardReads();
    await dashboard.lineTabs.first().click();
    await expect(dashboard.drawerItems).toHaveCount(32);
    await expect.poll(async () => (await dashboard.drawerScroll()).top).toBe(180);
    expect(reads().filter((read) => read.startsWith(apiPath(ITEMS)))).toEqual([]);
    await dragLine(page, dashboard.drawerDivider, 100);
    await expect(dashboard.drawerDivider).toHaveAttribute('aria-valuenow', '540');
    await page.reload();
    await expect(dashboard.drawerItems).toHaveCount(32);
    await expect(dashboard.drawerDivider).toHaveAttribute('aria-valuenow', '540');
    await expect.poll(async () => (await dashboard.drawerScroll()).top).toBe(180);

    await dashboard.row(names[0]).hover();
    await dashboard.rowItems(dashboard.row(names[0])).click();
    await expect(dashboard.drawerItems).toHaveCount(13);
    expect((await dashboard.drawerScroll()).top).toBe(0);
    // Closed, and opened on another row, it does not start where it was left.
    await dashboard.drawerList.evaluate((list) => (list.scrollTop = 90));
    await dashboard.drawerClose.click();
    await dashboard.all.click();
    await expect(dashboard.drawerItems).toHaveCount(32);
    await expect.poll(async () => (await dashboard.drawerScroll()).top).toBe(180);
    await dashboard.row(names[1]).hover();
    await dashboard.rowItems(dashboard.row(names[1])).click();
    await expect(dashboard.drawerItems).toHaveCount(3);
    expect((await dashboard.drawerScroll()).top).toBe(0);
  });
});
