/**
 * The items' drawer (F165.1): a panel at the right of the main area with the items behind a row, or
 * behind all of the view, a table. It opens from a row's sign, there under the pointer, from the All row,
 * from a table's row and from the Items toggle in the card's head, and closes by the toggle, its cross and
 * Esc, each in place of the entry, asking nothing but its list (F160.6). The list is at the grain picked,
 * else the view's own; a heading sorts it for the page alone; an item opened lists its calls, with a way
 * back to where the list was; the focus's ring stands on an item a view can be opened on (F164.7). It
 * scrolls both ways, its headings in sight and no cell wrapping, its scroll kept with the tab, and is kept
 * current on the walk's event. Its divider sets its width, a share of the window kept in the browser, one
 * for every tab. The list's own rules are `items-rules.spec.ts`'s. The figures are the tally's, on two
 * projects of the spec's own.
 */

import type { Locator, Page } from '@playwright/test';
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

/** The tally loaded on two projects of the person's: their ids and names, the first with the work item and the chat, the second with the job; the chip that keeps them; and a second load of it on two more, which the chip names too. */
async function tally(people: People, projects: Projects, collection: Collection) {
  const me = await people.signIn();
  const ids: string[] = [];
  const names = ['Recipes', 'Bikes', 'Pantry', 'Rides'].map((name) => makeUnique(name));
  for (const name of names) ids.push(await projects.make({ name, members: [me.handle!] }));
  await collection.loadScenario('tally', { 'recipe-box': ids[0], 'bike-log': ids[1] });
  const more = () => collection.loadScenario('tally', { 'recipe-box': ids[2], 'bike-log': ids[3] });
  return { recipes: ids[0], bikes: ids[1], names, chip: `c=project:${[...ids].sort().join(',')}`, more };
}

const historyLength = (page: Page) => page.evaluate(() => history.length);

/** The state the address names, its tab's id read off. */
const stateOf = (page: Page) => decodeURIComponent(new URL(page.url()).hash.replace(/^#dash\/[^/=]+\//, ''));

const box = async (locator: Locator) => (await locator.boundingBox())!;

const ITEMS = '/api/dashboard/items';

/** The tally's conversations, the earliest first, and what each cost. */
const SPICES = 'Sort the spices';
const JARS = 'Explore · Find where the jars are counted';
const CHAT = 'Project chat';
const RIDES = 'Tidy the ride notes';
const COSTS = ['$0.85', '$0.01', '$0.25', '$1.18'];

test.describe('The items’ drawer', () => {
  test('opens from a row’s sign, there under the pointer, on the items behind the row, and from All on them all, the chart narrowed beside it; the toggle, the cross and Esc close it, each in place of the entry, asking the list alone', { tag: '@core' }, async ({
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
    await expect(dashboard.items).toHaveAttribute('aria-pressed', 'false');
    await expect(dashboard.rowItems(row)).toBeHidden();

    await row.hover();
    await expect(dashboard.rowItems(row)).toBeVisible();
    await expect(dashboard.rowItems(row)).toHaveAccessibleName('The items behind this row');
    await dashboard.rowItems(row).hover();
    await expect(dashboard.tip).toBeHidden();
    await dashboard.rowItems(row).click();

    await expect(dashboard.drawerTitle).toHaveText(`Items of Project ${names[0]}`);
    await expect(dashboard.drawerNames).toHaveText([SPICES, JARS, CHAT]);
    await expect(dashboard.drawerCount).toHaveText('3 conversations');
    await expect(dashboard.drawerGrain).toHaveValue('conversation');
    await expect(dashboard.drawerTimes.first()).toHaveText(/^\d{1,2} [A-Z][a-z]{2}( \d{4})? \d{2}:\d{2}$/);
    expect(await dashboard.drawerColumn('Cost')).toEqual(COSTS.slice(0, 3));
    expect(await dashboard.drawerColumn('Calls')).toEqual(['7', '3', '3']);
    await expect(dashboard.items).toHaveAttribute('aria-pressed', 'true');
    expect(stateOf(page)).toBe(`${state}&d=items&sel=${recipes}`);
    const [main, drawer, chart] = [await box(dashboard.main), await box(dashboard.drawer), await box(dashboard.rowsChart)];
    expect(drawer.x).toBeCloseTo(main.x + main.width, 0);
    expect(drawer.y).toBeCloseTo(main.y, 0);
    expect(chart.width).toBeLessThan(wide.width / 2);
    expect(chart.x + chart.width).toBeLessThanOrEqual(drawer.x);

    await dashboard.all.click();
    await expect(dashboard.drawerTitle).toHaveText('Items of Project All');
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
  });

  test('opens from a table’s row, tinted while its items are listed, by its name with the keyboard and from its All row; the row of none has its own', async ({ page, people, projects, collection, shell, dashboard }) => {
    const { recipes, names, chip } = await tally(people, projects, collection);
    await shell.open(`${projectAddress(recipes)}${dashboardAddress(`t=all&by=project&p=table&m=cost.sum&${chip}&col=none`)}`);
    await dashboard.settled();
    const row = (name: string) => dashboard.tableRows.filter({ hasText: name });
    const plain = await row(names[1]).locator('td').first().evaluate((cell) => getComputedStyle(cell).backgroundColor);

    await dashboard.cells(row(names[1])).first().click();
    await expect(dashboard.drawerNames).toHaveText([RIDES]);
    await expect(dashboard.drawerTitle).toHaveText(`Items of Project ${names[1]}`);
    await page.mouse.move(0, 0);
    const tint = (name: string) => row(name).locator('td').first().evaluate((cell) => getComputedStyle(cell).backgroundColor);
    expect(await tint(names[1])).not.toBe(plain);
    expect(await tint(names[0])).toBe(plain);

    await row(names[0]).getByRole('button').focus();
    await page.keyboard.press('Enter');
    await expect(dashboard.drawerNames).toHaveText([SPICES, JARS, CHAT]);
    await dashboard.tableAll.click();
    await expect(dashboard.drawerNames).toHaveCount(4);
    await expect(dashboard.drawerTitle).toHaveText('Items of Project All');

    // By the unit of work a chat has none.
    await dashboard.go(dashboardAddress(`t=all&by=errand&p=table&m=cost.sum&${chip}&col=none&d=items`));
    await row('(No Errand)').click();
    await expect(dashboard.drawerTitle).toHaveText('Items of Errand (No Errand)');
    await expect(dashboard.drawerItems).not.toHaveCount(0);
    expect(stateOf(page)).toMatch(/&d=items&sel=~$/);
  });

  test('stands beside a series, on all of it, and stays as the presentation, the time and the By change, letting go of its row and its item', async ({ page, people, projects, collection, shell, dashboard }) => {
    const { recipes, bikes, names, chip } = await tally(people, projects, collection);
    const state = `t=all&by=project&m=cost.sum&${chip}&col=none`;
    await shell.open(`${projectAddress(recipes)}${dashboardAddress(`${state}&d=items&sel=${bikes}&ig=pturn`)}`);
    // Opened by a link, its row is named by what the server calls it.
    await expect(dashboard.drawerTitle).toHaveText(`Items of Project ${names[1]}`);
    await expect(dashboard.drawerNames).toHaveText(['Turn 1 · brief']);
    await dashboard.drawerItems.click();
    await expect(dashboard.drawerTitle).toHaveText(`Items of Project ${names[1]} › Pilot turn Turn 1 · brief`);

    await dashboard.timePresentation.click();
    await dashboard.grain('Day').click();
    await expect(dashboard.seriesPanels).toHaveCount(1);
    await expect(dashboard.drawerTitle).toHaveText('Items of Day All');
    await expect(dashboard.drawerCount).toHaveText('5 Pilot turns');
    const [plot, drawer] = [await box(dashboard.series), await box(dashboard.drawer)];
    expect(plot.x + plot.width).toBeLessThanOrEqual(drawer.x);

    await dashboard.rowsPresentation.click();
    await dashboard.by.click();
    await dashboard.entry('by', 'Model').pick.click();
    await expect(dashboard.drawerTitle).toHaveText('Items of Model All');
    expect(stateOf(page)).toBe(`t=all&by=model&m=cost.sum&${chip}&col=none&d=items`);
    await expect(dashboard.drawerNames).toHaveCount(4);
  });
});

test.describe('The list', () => {
  test('is at the grain picked; an item opened lists its calls, each with its conversation where they lie in several, and the way back leads to the list where it was, asking nothing again', async ({
    page,
    people,
    projects,
    collection,
    shell,
    dashboard,
  }) => {
    const { recipes, chip } = await tally(people, projects, collection);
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
    await expect(dashboard.drawerNames.first()).toHaveText('Call 1');
    await expect(dashboard.drawerTimes.first()).toHaveText(/ \d{2}:\d{2}:\d{2}$/);
    expect(new Set(await dashboard.drawerColumn('Conversation'))).toEqual(new Set([SPICES, JARS]));
    // A call's tokens stand by their kinds too, and a cache miss is said of the one that had it alone.
    expect((await dashboard.drawerColumn('Input'))[0]).toBe('1.3k');
    expect((await dashboard.drawerColumn('Cache miss')).filter((miss) => miss !== '')).toEqual(['Cache miss']);
    await expect(dashboard.drawerGrain).toHaveCount(0);
    expect((await dashboard.drawerScroll()).top).toBe(0);

    await dashboard.drawerBack.click();
    await expect(dashboard.drawerCount).toHaveText('5 Pilot turns');
    await expect.poll(async () => (await dashboard.drawerScroll()).top).toBe(25);
    // By the keyboard, the item's name is a button.
    await dashboard.drawerItem('Turn 2 · continuation').getByRole('button').focus();
    await page.keyboard.press('Enter');
    await expect(dashboard.drawerCount).toHaveText('2 calls');
    await expect(dashboard.drawerSort('Conversation')).toHaveCount(0);

    await fetches.landed();
    expect(await historyLength(page)).toBe(entries);
    expect([...new Set(reads().map((read) => read.split(' ')[0]))]).toEqual([ITEMS]);
    expect(reads()).toHaveLength(3);
  });

  test('has an event’s row lead to the call that holds it, named by the event’s kind; the grains it offers are the catalogue’s', async ({ page, people, projects, collection, shell, dashboard }) => {
    const { recipes, chip } = await tally(people, projects, collection);
    await shell.open(`${projectAddress(recipes)}${dashboardAddress(`t=all&by=project&m=cost.sum&${chip}&col=none&d=items&ig=event`)}`);

    await expect(dashboard.drawerCount).toHaveText('4 events');
    await expect.poll(() => dashboard.drawerGrain.locator('option').allTextContents()).toEqual(expect.arrayContaining(['Projects', 'Pilot sessions', 'Conversations', 'Calls', 'Events']));
    expect(await dashboard.drawerColumn('Event kind')).toEqual(['Compaction', 'Cache miss', 'Cache miss', 'Wait past the cache\'s lifetime']);
    await expect(dashboard.drawerNames.first()).toHaveText(/ \d{2}:\d{2}:\d{2}$/);
    await dashboard.drawerItems.first().click();
    await expect(dashboard.drawerTitle).toHaveText('Items of Project All › Event Compaction');
    await expect(dashboard.drawerCount).toHaveText('1 call');
    await page.reload();
    await expect(dashboard.drawerTitle).toHaveText('Items of Project All › Event Compaction');
    await expect(dashboard.drawerNames).toHaveText(['Call 4']);
  });

  test('is sorted by a heading, largest first and then the other way, asking nothing, for the page alone: held over another tab, gone after a reload', async ({ page, people, projects, collection, shell, dashboard }) => {
    const { recipes, names, chip } = await tally(people, projects, collection);
    const state = `t=all&by=project&m=cost.sum&${chip}&col=none&d=items`;
    const fetches = new PageFetches(page);
    await shell.open(`${projectAddress(recipes)}${dashboardAddress(state)}`);
    await dashboard.settled();
    await expect(dashboard.drawerNames).toHaveText([SPICES, JARS, CHAT, RIDES]);
    await expect(dashboard.drawerSort('First call')).toHaveText('First call▲');
    await fetches.landed();
    const reads = dashboard.dashboardReads();

    await dashboard.drawerSort('Cost').click();
    await expect(dashboard.drawerNames).toHaveText([RIDES, SPICES, CHAT, JARS]);
    await expect(dashboard.drawerSort('Cost')).toHaveText('Cost▼');
    await expect(dashboard.drawerSort('First call')).toHaveText('First call');
    await dashboard.drawerSort('Cost').click();
    await expect(dashboard.drawerNames).toHaveText([JARS, CHAT, SPICES, RIDES]);
    await dashboard.drawerSort('Conversation').click();
    await expect(dashboard.drawerNames).toHaveText([RIDES, SPICES, CHAT, JARS]);
    expect(reads()).toEqual([]);
    expect(stateOf(page)).toBe(state);

    // The list of another row stands by it, a list of calls in its own order.
    await dashboard.drawerSort('Cost').click();
    await dashboard.row(names[0]).hover();
    await dashboard.rowItems(dashboard.row(names[0])).click();
    await expect(dashboard.drawerNames).toHaveText([SPICES, CHAT, JARS]);
    await dashboard.drawerGrain.selectOption('call');
    await expect(dashboard.drawerSort('Time')).toHaveText('Time▲');
    await dashboard.drawerGrain.selectOption('conversation');
    await expect(dashboard.drawerNames).toHaveText([SPICES, CHAT, JARS]);
    await dashboard.newView.click();
    await dashboard.lineTabs.first().click();
    await expect(dashboard.drawerNames).toHaveText([SPICES, CHAT, JARS]);

    await page.reload();
    await expect(dashboard.drawerNames).toHaveText([SPICES, JARS, CHAT]);
  });

  test('says how many items there are where it holds the first of them alone', async ({ people, projects, collection, shell, dashboard, dashboardBounds }) => {
    const { recipes, chip } = await tally(people, projects, collection);
    await dashboardBounds.set({ items: 2 });
    await shell.open(`${projectAddress(recipes)}${dashboardAddress(`t=all&by=project&m=cost.sum&${chip}&col=none&d=items`)}`);

    await expect(dashboard.drawerCount).toHaveText('The first 2 of 4 conversations, in time order');
    await expect(dashboard.drawerNames).toHaveText([SPICES, JARS]);
  });

  test('that is refused stands in the banner with its Retry, the view drawn and the drawer saying so; one with no items says that', async ({ page, people, projects, collection, shell, dashboard, dashboardBounds }) => {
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

    await dashboard.go(dashboardAddress(`t=all&by=project&m=cost.sum&${chip}&c=source:standalone&col=none&d=items`));
    await expect(dashboard.drawerEmpty).toHaveText('Nothing in this scope');
    await expect(dashboard.drawerCount).toHaveText('0 conversations');
  });

  test('has the focus’s ring on an item a view can be opened on, under the pointer, which opens it with the drawer closed, and at rest on the focus’s, which drops it; an item of a part with no things has none', async ({
    page,
    people,
    projects,
    collection,
    shell,
    dashboard,
  }) => {
    const { recipes, chip } = await tally(people, projects, collection);
    const state = `t=all&by=model&m=cost.sum&${chip}&col=none`;
    await shell.open(`${projectAddress(recipes)}${dashboardAddress(`${state}&d=items`)}`);
    await dashboard.settled();
    await expect(dashboard.drawerNames).toHaveCount(4);
    await expect(dashboard.ring(dashboard.drawer)).toHaveCount(0);
    await dashboard.drawerGrain.selectOption('psession');
    await expect(dashboard.drawerNames).toHaveText(['#2 Sort the spices', CHAT, '#2 Tidy the ride notes']);
    const chat = dashboard.drawerItem(CHAT);
    await expect(dashboard.ring(chat)).toBeHidden();
    await chat.hover();
    await expect(dashboard.ring(chat)).toBeVisible();
    await expect(dashboard.ring(chat)).toHaveAccessibleName('Focus on this Pilot session: open the view on it');
    const key = await chat.getAttribute('data-key');

    await dashboard.ring(chat).click();
    await expect(dashboard.pathValues.last()).toHaveText(CHAT);
    expect(stateOf(page)).toMatch(new RegExp(`&f=psession:${key}$`));
    await expect(dashboard.drawer).toHaveCount(0);

    await dashboard.go(dashboardAddress(`${state}&d=items&ig=psession&f=psession:${key}`));
    await expect(dashboard.drawerNames).toHaveCount(3);
    await expect(dashboard.ring(chat)).toBeVisible();
    await expect(dashboard.ring(chat)).toHaveAccessibleName('The focus. A click drops it; the drill path and the filters stay');
    await expect(dashboard.ring(dashboard.drawerItem('#2 Sort the spices'))).toBeHidden();
    const entries = await historyLength(page);
    await dashboard.ring(chat).click();
    await expect.poll(() => stateOf(page)).toBe(`${state}&d=items&ig=psession`);
    expect(await historyLength(page)).toBe(entries + 1);
    await expect(dashboard.drawerNames).toHaveCount(3);
  });

  test('scrolls both ways, its headings in sight and no cell wrapping, and comes back where it was after another tab and a reload, another list at its top; the walk’s event reads it again in place', async ({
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
    const head = dashboard.drawerSort('Cost');
    const top = (await box(head)).y;
    const heights = await dashboard.drawerItems.evaluateAll((rows) => rows.map((row) => row.getBoundingClientRect().height));
    expect(Math.max(...heights) - Math.min(...heights)).toBeLessThan(2);

    await dashboard.drawerList.evaluate((list) => list.scrollTo(300, 180));
    expect(await dashboard.drawerScroll()).toEqual({ top: 180, left: 300 });
    expect((await box(head)).y).toBeCloseTo(top, 0);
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
    expect(reads().filter((read) => read.startsWith(ITEMS))).toEqual([]);
    await page.reload();
    await expect(dashboard.drawerItems).toHaveCount(32);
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

test.describe('The drawer’s width', () => {
  test.use({ viewport: { width: 1600, height: 800 } });

  const now = (line: Locator, width: number) => expect(line).toHaveAttribute('aria-valuenow', String(width));

  test('is half the window until its divider is dragged or moved by the arrow keys, then kept as a share of the window, one for every tab, after a reload too; the chart draws at the width it leaves', async ({ page, people, projects, collection, shell, dashboard }) => {
    const { recipes, chip } = await tally(people, projects, collection);
    const state = `t=all&by=project&m=cost.sum&${chip}&col=none&d=items`;
    await shell.open(`${projectAddress(recipes)}${dashboardAddress(state)}`);
    await dashboard.settled();
    await now(dashboard.drawerDivider, 800);
    expect((await box(dashboard.drawer)).width).toBeCloseTo(800, 0);
    const chart = (await box(dashboard.rowsChart)).width;

    await dragLine(page, dashboard.drawerDivider, 200);
    await now(dashboard.drawerDivider, 600);
    expect((await box(dashboard.drawer)).width).toBeCloseTo(600, 0);
    await expect.poll(async () => (await box(dashboard.rowsChart)).width).toBeCloseTo(chart + 200, 0);
    await dashboard.drawerDivider.focus();
    await page.keyboard.press('ArrowLeft');
    await now(dashboard.drawerDivider, 616);
    await page.keyboard.press('ArrowRight');
    await now(dashboard.drawerDivider, 600);

    await dashboard.go(dashboardAddress(state.replace('by=project', 'by=model'), 'beside'));
    await now(dashboard.drawerDivider, 600);
    await page.reload();
    await now(dashboard.drawerDivider, 600);
    // Three eighths of another window.
    await page.setViewportSize({ width: 1200, height: 800 });
    await now(dashboard.drawerDivider, 450);
  });

  test('is no narrower than 360 px and leaves 440 px to the main area, one held in for want of room staying kept; what opens beside it stays in the main area’s sight, and Esc closes that first', async ({ page, people, projects, collection, shell, dashboard }) => {
    const { recipes } = await tally(people, projects, collection);
    await shell.open(`${projectAddress(recipes)}${dashboardAddress(`t=all&by=project&m=cost.sum&c=project:${recipes}&col=none&d=items`)}`);
    await dashboard.settled();
    await dragLine(page, dashboard.drawerDivider, 700);
    await now(dashboard.drawerDivider, 360);
    await expect(dashboard.drawerDivider).toHaveAttribute('aria-valuemin', '360');
    await dragLine(page, dashboard.drawerDivider, -1000);
    await now(dashboard.drawerDivider, 1160);
    const main = await box(dashboard.main);
    expect(main.width).toBeCloseTo(440, 0);

    // The picker's button stands too near the main area's end for the picker to open under it.
    await expect(dashboard.chips).toContainText('Recipes');
    expect(main.x + main.width - (await box(dashboard.addFilter)).x).toBeLessThan(200);
    await dashboard.addFilter.click();
    const picker = await box(page.getByTestId('dashboard.filter.picker'));
    expect(picker.x).toBeGreaterThanOrEqual(main.x);
    expect(picker.x + picker.width).toBeLessThanOrEqual(main.x + main.width);
    await page.keyboard.press('Escape');
    await expect(page.getByTestId('dashboard.filter.picker')).toHaveCount(0);
    await expect(dashboard.drawer).toBeVisible();

    await page.setViewportSize({ width: 1000, height: 800 });
    await now(dashboard.drawerDivider, 560);
    await page.setViewportSize({ width: 1600, height: 800 });
    await now(dashboard.drawerDivider, 1160);
    await page.keyboard.press('Escape');
    await expect(dashboard.drawer).toHaveCount(0);
  });

  test('follows the pointer at 110 % too, the chart’s crosshair with it', async ({ page, people, projects, collection, shell, dashboard }) => {
    await page.addInitScript(() => localStorage.setItem('pilot', JSON.stringify({ ...JSON.parse(localStorage.getItem('pilot') ?? '{}'), size: 4 })));
    const { recipes, chip } = await tally(people, projects, collection);
    await shell.open(`${projectAddress(recipes)}${dashboardAddress(`t=all&by=project&m=cost.sum&${chip}&col=none&d=items`)}`);
    await dashboard.settled();
    const before = await box(dashboard.drawerDivider);
    expect(before.x + before.width / 2).toBeCloseTo(800, -1);

    await dragLine(page, dashboard.drawerDivider, 150, false);
    const held = await box(dashboard.drawerDivider);
    expect(Math.abs(held.x - before.x - 150)).toBeLessThanOrEqual(1);
    await page.mouse.up();
    expect((await box(dashboard.drawerDivider)).x).toBeCloseTo(held.x, 0);

    const bar = await box(dashboard.rows.first().locator('.bseg').first());
    const at = bar.x + bar.width / 2;
    await page.mouse.move(at, bar.y + bar.height / 2);
    const cross = await box(dashboard.cross.first());
    expect(Math.abs(cross.x + cross.width / 2 - at)).toBeLessThanOrEqual(1);
  });
});
