/**
 * One call selected in the conversation the drawer reads (F165.6): from the rail, from its bar or from its
 * row by Call, marked in all three, the other two scrolled to it and the one it was pressed in left where it
 * is, every press doing so, one on the call selected already too. It is the state's `call=`, in place of the
 * entry, and asks nothing. The call stands where the person has it as the rows are sorted and the drawer
 * takes another width; a link, a tab come back to and a reload open the reader at it, the rows standing where
 * they open. The rail's steps are `reader.spec.ts`'s. The conversations are the tally's, on two projects of
 * the spec's own, its 16 calls the rows, in a window too low for them.
 */

import type { Locator, Page } from '@playwright/test';
import type { components } from '@/lib/api/generated/types';
import { test, expect } from '../support/fixtures';
import type { Collection } from '../support/collection';
import { dragLine } from '../support/drag-line';
import { makeUnique } from '../support/helpers';
import { PageFetches } from '../support/network';
import { dashboardAddress, type DashboardPage } from '../support/page-objects/dashboard-page';
import type { People } from '../support/people';
import { projectAddress, type Projects } from '../support/projects';
import { setDesktopViewport } from '../support/screen';

type Calls = components['schemas']['CallsResponseSchema.ac264a0'];

interface Parts {
  page: Page;
  backendUrl: string;
  people: People;
  projects: Projects;
  collection: Collection;
  shell: { open: (address: string) => Promise<void> };
  dashboard: DashboardPage;
}

/** The tally loaded, in a window too low for its rows: the view of them by Call, that view with the work item's conversation read, the ids of its calls, in its order, and a way to open a state of the two, which waits for nothing more to come. */
async function loaded({ page, backendUrl, people, projects, collection, shell, dashboard }: Parts) {
  await setDesktopViewport(page, { width: 2000, height: 420 });
  const me = await people.signIn();
  const ids: string[] = [];
  for (const name of ['Recipes', 'Bikes']) ids.push(await projects.make({ name: makeUnique(name), members: [me.handle!] }));
  const [spices] = await collection.loadScenario('tally', { 'recipe-box': ids[0], 'bike-log': ids[1] });
  const response = await page.request.get(`${backendUrl}/api/dashboard/conversations/${spices.id}/calls`, { params: { state: 't=all&by=conversation&m=cost.sum&col=none' } });
  expect(response.status(), await response.text()).toBe(200);
  const calls = ((await response.json()) as Calls).calls.map((call) => String(call.call));
  const view = `t=all&by=call&m=cost.sum&m=ctx.max&c=project:${[...ids].sort().join(',')}&col=none`;
  const open = async (state: string) => {
    await shell.open(`${projectAddress(ids[0])}${dashboardAddress(state)}`);
    await expect(dashboard.rows).not.toHaveCount(0);
    await dashboard.settled();
    await expect(dashboard.reader.conversation.and(page.locator('[aria-busy="true"]'))).toHaveCount(0);
    await new PageFetches(page).landed();
  };
  return { view, reading: `${view}&d=items&it=conversation,${spices.id}`, calls, open };
}

const historyLength = (page: Page) => page.evaluate(() => history.length);

/** The state the address names, its tab's id read off. */
const stateOf = (page: Page) => decodeURIComponent(new URL(page.url()).hash.replace(/^#dash\/[^/=]+\//, ''));

/** Whether a place that stood at `stood` still does: to the pixel, a line's height being half of one. */
const stands = (now: number, stood: number) => expect(Math.abs(now - stood)).toBeLessThanOrEqual(1);

/** Where the call named `name` begins in the conversation's box, its day and its wait over its bar. */
const beginsAt = ({ reader }: DashboardPage, name: string) =>
  reader.bar(name).evaluate((bar) => {
    const section = bar.closest('section')!;
    const before = section.previousElementSibling;
    const start = before === null || before.matches('section') ? section : before;
    return start.getBoundingClientRect().top - bar.closest('.rd-conversation')!.getBoundingClientRect().top;
  });

/** The main area scrolled to `top`, `Infinity` its foot. */
const scrollMain = (dashboard: DashboardPage, top: number) => dashboard.main.evaluate((main, to) => (main.scrollTop = Math.min(to, main.scrollHeight)), top);

/** The conversation scrolled so that the call named `name` begins `under` pixels under its top. */
async function readAt(dashboard: DashboardPage, name: string, under: number): Promise<void> {
  const begins = await beginsAt(dashboard, name);
  await dashboard.reader.conversation.evaluate((box, by) => (box.scrollTop += by), begins - under);
  stands(await beginsAt(dashboard, name), under);
}

/** The call named `name`, the row `id` its, is the one marked in all three. */
async function expectMarked(dashboard: DashboardPage, name: string, id: string): Promise<void> {
  await expect(dashboard.callRow(id)).toHaveAttribute('aria-current', 'true');
  expect(await dashboard.selectedRows()).toEqual([id]);
  // A reader opened anew has its calls to come.
  await expect.poll(() => dashboard.reader.selected()).toEqual({ lines: [name], bars: [name] });
}

test('A call selected on the rail, by its bar and by its row is marked in all three, the other two scrolled to it and the one pressed left where it is, in place of the entry and asking nothing', { tag: '@core' }, async ({
  page,
  backendUrl,
  people,
  projects,
  collection,
  shell,
  dashboard,
}) => {
  const { reading, calls, open } = await loaded({ page, backendUrl, people, projects, collection, shell, dashboard });
  await open(reading);
  const { reader } = dashboard;
  const row = (call: number) => dashboard.callRow(calls[call - 1]);
  expect(await dashboard.selectedRows()).toEqual([]);
  const [entries, reads] = [await historyLength(page), dashboard.dashboardReads()];

  // On the rail, its row far down the list.
  await scrollMain(dashboard, 0);
  expect(await dashboard.rowInSight(row(5))).toBe(false);
  await reader.line('Call 5').click();
  await expectMarked(dashboard, 'Call 5', calls[4]);
  stands(await beginsAt(dashboard, 'Call 5'), 0);
  expect(await dashboard.rowInSight(row(5))).toBe(true);

  // By its bar, further down the conversation than its top.
  await readAt(dashboard, 'Call 3', 90);
  await scrollMain(dashboard, 0);
  expect(await dashboard.rowInSight(row(3))).toBe(false);
  await reader.bar('Call 3').getByText('Cost').click();
  await expectMarked(dashboard, 'Call 3', calls[2]);
  stands(await beginsAt(dashboard, 'Call 3'), 90);
  expect(await dashboard.rowInSight(row(3))).toBe(true);
  expect(await reader.inSight(reader.line('Call 3'))).toBe(true);
  expect(stateOf(page)).toBe(`${reading}&call=${calls[2]}`);

  // By its row, at the main area's foot.
  await scrollMain(dashboard, 0);
  await row(1).scrollIntoViewIfNeeded();
  const main = await dashboard.scrollTop();
  await row(1).getByTestId('dashboard.row.value').first().click();
  await expectMarked(dashboard, 'Call 1', calls[0]);
  expect(await dashboard.scrollTop()).toBe(main);
  stands(await beginsAt(dashboard, 'Call 1'), 0);
  expect(await reader.inSight(reader.line('Call 1'))).toBe(true);

  await new PageFetches(page).landed();
  expect(reads()).toEqual([]);
  expect(await historyLength(page)).toBe(entries);
  await expect(dashboard.banner).toHaveCount(0);
});

test('A press on the call selected already goes to it again: on its line the conversation and the rows, by its bar the rows, by its row the conversation', async ({ page, backendUrl, people, projects, collection, shell, dashboard }) => {
  const { reading, calls, open } = await loaded({ page, backendUrl, people, projects, collection, shell, dashboard });
  await open(reading);
  const { reader } = dashboard;
  const row = dashboard.callRow(calls[4]);
  await reader.line('Call 5').click();
  const away = async (under: number) => {
    await readAt(dashboard, 'Call 5', under);
    await scrollMain(dashboard, 0);
    expect(await dashboard.rowInSight(row)).toBe(false);
  };

  await away(150);
  await reader.line('Call 5').click();
  await expect.poll(() => dashboard.rowInSight(row)).toBe(true);
  stands(await beginsAt(dashboard, 'Call 5'), 0);

  await away(60);
  await reader.bar('Call 5').click();
  await expect.poll(() => dashboard.rowInSight(row)).toBe(true);
  stands(await beginsAt(dashboard, 'Call 5'), 60);

  await readAt(dashboard, 'Call 5', 150);
  const main = await dashboard.scrollTop();
  await row.getByTestId('dashboard.row.value').first().click();
  await expect.poll(() => beginsAt(dashboard, 'Call 5')).toBeCloseTo(0, 0);
  expect(await dashboard.scrollTop()).toBe(main);
  await expectMarked(dashboard, 'Call 5', calls[4]);
});

test('The call selected stands where the person has it as the rows are sorted, its row marked in its new place, and as the drawer takes another width, whichever way it was selected', async ({ page, backendUrl, people, projects, collection, shell, dashboard }) => {
  const { reading, calls, open } = await loaded({ page, backendUrl, people, projects, collection, shell, dashboard });
  await open(reading);
  const { reader } = dashboard;
  const placeAmongRows = () => dashboard.rows.evaluateAll((rows, key) => rows.findIndex((row) => row.getAttribute('data-key') === key), calls[3]);
  const height = (name: string) => reader.texts(name).evaluate((texts: HTMLElement) => texts.offsetHeight);

  await reader.line('Call 4').click();
  const place = await placeAmongRows();
  await scrollMain(dashboard, 0);
  await dashboard.measure('Peak context').sort.click();
  await expect.poll(placeAmongRows).not.toBe(place);
  await expect(dashboard.card).toHaveAttribute('aria-busy', 'false');
  await expectMarked(dashboard, 'Call 4', calls[3]);
  stands(await beginsAt(dashboard, 'Call 4'), 0);
  expect(await dashboard.scrollTop()).toBe(0);

  // Narrower, the texts above it wrap to more lines.
  const above = await height('Call 1');
  await dragLine(page, dashboard.drawerDivider, 330);
  expect(await height('Call 1')).toBeGreaterThan(above);
  stands(await beginsAt(dashboard, 'Call 4'), 0);

  await readAt(dashboard, 'Call 4', 120);
  await reader.bar('Call 4').getByText('Cost').click();
  await dragLine(page, dashboard.drawerDivider, -330);
  expect(await height('Call 1')).toBe(above);
  stands(await beginsAt(dashboard, 'Call 4'), 120);
  await expectMarked(dashboard, 'Call 4', calls[3]);
});

test('A row pressed stays where it was as the drawer opens beside it and as its divider is dragged, though more wraps over the rows, and one far down the list too', async ({ page, backendUrl, people, projects, collection, shell, dashboard }) => {
  const { view, calls, open } = await loaded({ page, backendUrl, people, projects, collection, shell, dashboard });
  await setDesktopViewport(page, { width: 1600, height: 600 });
  await open(view.replace('col=none', 'col=call_class'));
  const top = (call: number) => dashboard.callRow(calls[call - 1]).evaluate((row) => row.querySelector('.bg')!.getBoundingClientRect().top);
  const over = () => dashboard.rowsChart.evaluate((chart) => (chart as Element).getBoundingClientRect().top + chart.closest('.dash-main')!.scrollTop);

  for (const [call, scroll] of [
    [6, 0],
    [3, 150],
  ]) {
    await scrollMain(dashboard, scroll);
    const [stood, height] = [await top(call), await over()];
    await dashboard.callRow(calls[call - 1]).getByTestId('dashboard.row.value').first().click();
    await expectMarked(dashboard, `Call ${call}`, calls[call - 1]);
    expect(await over()).toBeGreaterThan(height);
    stands(await top(call), stood);

    // The main area at its least: more wraps yet.
    const wraps = await over();
    await dragLine(page, dashboard.drawerDivider, -500);
    expect(await over()).toBeGreaterThan(wraps);
    stands(await top(call), stood);
    await dragLine(page, dashboard.drawerDivider, 360);
    stands(await top(call), stood);
    await dashboard.drawerClose.click();
    await expect(dashboard.drawer).toHaveCount(0);
  }
});

test('So do a row whose items are opened by its sign and the All row, and a view in another place opens at its top beside the list', async ({ page, backendUrl, people, projects, collection, shell, dashboard }) => {
  const { view, calls, open } = await loaded({ page, backendUrl, people, projects, collection, shell, dashboard });
  await setDesktopViewport(page, { width: 1600, height: 600 });
  const colored = view.replace('col=none', 'col=call_class');
  await open(colored);
  const topOf = (row: Locator) => row.evaluate((element) => element.firstElementChild!.getBoundingClientRect().top);
  const over = () => dashboard.rowsChart.evaluate((chart) => (chart as Element).getBoundingClientRect().top + chart.closest('.dash-main')!.scrollTop);
  const row = dashboard.callRow(calls[5]);
  for (const [pressed, press] of [
    [row, () => dashboard.rowItems(row).click()],
    [dashboard.all, () => dashboard.all.click()],
  ] as const) {
    await pressed.hover();
    const [stood, height] = [await topOf(pressed), await over()];
    await press();
    await expect(dashboard.drawerItems).not.toHaveCount(0);
    expect(await over()).toBeGreaterThan(height);
    stands(await topOf(pressed), stood);
    if (pressed === row) await dashboard.drawerClose.click();
  }

  // As many rows, of another time.
  await dashboard.go(dashboardAddress(`${colored.replace('t=all', 't=c,2020-01-01,')}&d=items`));
  await expect.poll(() => dashboard.scrollTop()).toBe(0);
  await dashboard.settled();
  expect(await dashboard.scrollTop()).toBe(0);
  await expect(dashboard.rows).toHaveCount(16);
});

test('Rows that are no Calls have none marked and stand where they are, whatever is selected in the reader', async ({ page, backendUrl, people, projects, collection, shell, dashboard }) => {
  const { reading, open } = await loaded({ page, backendUrl, people, projects, collection, shell, dashboard });
  await open(reading.replace('by=call', 'by=pturn'));
  await scrollMain(dashboard, 40);
  await dashboard.reader.line('Call 5').click();
  expect((await dashboard.reader.selected()).bars).toEqual(['Call 5']);
  expect(await dashboard.selectedRows()).toEqual([]);
  expect(await dashboard.scrollTop()).toBe(40);
});

test('A link opens the reader at its call, its row marked and the rows at their top, also as the quick filters take another line over them', async ({ page, backendUrl, people, projects, collection, shell, dashboard }) => {
  const { reading, calls, open } = await loaded({ page, backendUrl, people, projects, collection, shell, dashboard });
  // As narrow that they do as their counts come.
  await setDesktopViewport(page, { width: 1600, height: 420 });
  await open(`${reading}&call=${calls[4]}`);
  await expectMarked(dashboard, 'Call 5', calls[4]);
  stands(await beginsAt(dashboard, 'Call 5'), 0);
  expect(await dashboard.scrollTop()).toBe(0);
  expect(await dashboard.rowInSight(dashboard.callRow(calls[4]))).toBe(false);
});

test('Another tab and a reload find the call selected in all three, the reader and the rows where they were left', async ({ page, backendUrl, people, projects, collection, shell, dashboard }) => {
  const { reading, calls, open } = await loaded({ page, backendUrl, people, projects, collection, shell, dashboard });
  await open(`${reading}&call=${calls[4]}`);
  const { reader } = dashboard;
  await scrollMain(dashboard, 100);
  await readAt(dashboard, 'Call 5', 60);
  await expect.poll(() => dashboard.keptScroll('t1')).toMatchObject({ main: 100 });
  for (const leave of [
    async () => {
      await dashboard.newView.click();
      await dashboard.lineTabs.first().click();
    },
    () => page.reload(),
  ]) {
    await leave();
    await expect(dashboard.rows).toHaveCount(16);
    await expect(reader.conversation).toHaveAttribute('aria-busy', 'false');
    await expectMarked(dashboard, 'Call 5', calls[4]);
    await expect.poll(() => beginsAt(dashboard, 'Call 5')).toBeCloseTo(60, 0);
    await expect.poll(() => dashboard.scrollTop()).toBe(100);
  }
});

test('A reload finds the rows where they were left also as the quick filters take another line over them', async ({ page, backendUrl, people, projects, collection, shell, dashboard }) => {
  const { reading, open } = await loaded({ page, backendUrl, people, projects, collection, shell, dashboard });
  await setDesktopViewport(page, { width: 1600, height: 420 });
  await open(reading);
  await scrollMain(dashboard, 100);
  await expect.poll(() => dashboard.keptScroll('t1')).toMatchObject({ main: 100 });
  await page.reload();
  await expect(dashboard.rows).toHaveCount(16);
  // The counts, which take another line, come once the rows stand.
  await dashboard.settled();
  expect(await dashboard.scrollTop()).toBe(100);
});

test('A call opened from the drawer’s list is brought into sight among the rows, whose mark goes as the drawer closes or lists again; at 110 % its row comes into sight too', async ({ page, backendUrl, people, projects, collection, shell, dashboard }) => {
  await page.addInitScript(() => localStorage.setItem('pilot', JSON.stringify({ ...JSON.parse(localStorage.getItem('pilot') ?? '{}'), size: 4 })));
  const { view, calls, open } = await loaded({ page, backendUrl, people, projects, collection, shell, dashboard });
  await setDesktopViewport(page, { width: 2000, height: 460 });
  await open(`${view}&d=items&ig=call`);
  const { reader } = dashboard;
  await expect(dashboard.drawerItems).toHaveCount(16);
  await scrollMain(dashboard, 0);
  const row = dashboard.callRow(calls[4]);
  expect(await dashboard.rowInSight(row)).toBe(false);

  await dashboard.drawerItems.and(page.locator(`[data-key="${calls[4]}"]`)).click();
  await expect(reader.lines).toHaveCount(7);
  await expectMarked(dashboard, 'Call 5', calls[4]);
  expect(await dashboard.rowInSight(row)).toBe(true);

  await reader.back.click();
  await expect(dashboard.drawerItems).toHaveCount(16);
  expect(await dashboard.selectedRows()).toEqual([]);
  await dashboard.drawerItems.and(page.locator(`[data-key="${calls[4]}"]`)).click();
  await expect(row).toHaveAttribute('aria-current', 'true');
  await dashboard.drawerClose.click();
  await expect(dashboard.drawer).toHaveCount(0);
  expect(await dashboard.selectedRows()).toEqual([]);
});
