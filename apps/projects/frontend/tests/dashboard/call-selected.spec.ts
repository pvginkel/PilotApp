/**
 * One call selected in the conversation the drawer reads (F165.6): from the rail, from its bar, from its
 * row by Call or from the drawer's list, marked in all three, the others going to it, every press doing so,
 * one on the call selected already too. It is the state's `call=`, in place of the entry, and asks nothing;
 * a link, a tab come back to and a reload open the reader at it, the rows standing where they open. Where
 * the rows and the conversation stand after each press, as the rows are sorted and as the drawer takes
 * another width is `rows-chart-selected.browser.test.tsx`'s and `reader-scroll.browser.test.tsx`'s. The
 * conversations are the tally's, on two projects of the spec's own, its 16 calls the rows, in a window too
 * low for them.
 */

import type { Page } from '@playwright/test';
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
  const response = await page.request.get(`${backendUrl}/api/projects/ui/dashboard/conversations/${spices.id}/calls`, { params: { state: 't=all&by=conversation&m=cost.sum&col=none' } });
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

test('A call selected on the rail, by its bar, by its row and from the drawer’s list is marked in all three and in sight, again at a press on the one selected already, in place of the entry and asking nothing; no row is marked as the drawer lists again or closes', { tag: ['@core', '@flow'] }, async ({
  page,
  backendUrl,
  people,
  projects,
  collection,
  shell,
  dashboard,
}) => {
  const { view, reading, calls, open } = await loaded({ page, backendUrl, people, projects, collection, shell, dashboard });
  await open(`${view}&d=items&ig=call`);
  const { reader } = dashboard;
  const row = (call: number) => dashboard.callRow(calls[call - 1]);
  /** The main area at its top, the row of `call` far down it. */
  const away = async (call: number) => {
    await scrollMain(dashboard, 0);
    expect(await dashboard.rowInSight(row(call))).toBe(false);
  };

  // From the drawer's list, and back to it.
  const item = dashboard.drawerItems.and(page.locator(`[data-key="${calls[4]}"]`));
  await expect(dashboard.drawerItems).toHaveCount(16);
  await away(5);
  await item.click();
  await expect(reader.lines).toHaveCount(7);
  await expectMarked(dashboard, 'Call 5', calls[4]);
  expect(await dashboard.rowInSight(row(5))).toBe(true);
  await reader.back.click();
  await expect(dashboard.drawerItems).toHaveCount(16);
  expect(await dashboard.selectedRows()).toEqual([]);
  await item.click();
  await expectMarked(dashboard, 'Call 5', calls[4]);
  // The full texts are asked only once the reading has come, which the way back can have ended.
  await expect(reader.conversation).toHaveAttribute('aria-busy', 'false');
  await new PageFetches(page).landed();
  const [entries, reads] = [await historyLength(page), dashboard.dashboardReads()];

  // On the rail.
  await away(3);
  await reader.line('Call 3').click();
  await expectMarked(dashboard, 'Call 3', calls[2]);
  stands(await beginsAt(dashboard, 'Call 3'), 0);
  expect(await dashboard.rowInSight(row(3))).toBe(true);

  // By its bar, which stays where it was pressed.
  await readAt(dashboard, 'Call 5', 90);
  await away(5);
  await reader.bar('Call 5').getByText('Cost').click();
  await expectMarked(dashboard, 'Call 5', calls[4]);
  stands(await beginsAt(dashboard, 'Call 5'), 90);
  expect(await dashboard.rowInSight(row(5))).toBe(true);

  // Again, though the address stays as it is.
  await away(5);
  await reader.line('Call 5').click();
  await expect.poll(() => dashboard.rowInSight(row(5))).toBe(true);
  expect(stateOf(page)).toBe(`${reading.replace('&d=items', '&d=items&ig=call')}&call=${calls[4]}`);

  // By its row, at the main area's foot, which stays there.
  await scrollMain(dashboard, 0);
  await row(1).scrollIntoViewIfNeeded();
  const main = await dashboard.scrollTop();
  await row(1).getByTestId('dashboard.row.value').first().click();
  await expectMarked(dashboard, 'Call 1', calls[0]);
  expect(await dashboard.scrollTop()).toBe(main);
  stands(await beginsAt(dashboard, 'Call 1'), 0);

  await new PageFetches(page).landed();
  expect(reads()).toEqual([]);
  expect(await historyLength(page)).toBe(entries);
  await expect(dashboard.banner).toHaveCount(0);

  await dashboard.drawerClose.click();
  await expect(dashboard.drawer).toHaveCount(0);
  expect(await dashboard.selectedRows()).toEqual([]);
});

test('A link, another tab and a reload find the call selected in all three, the reader and the rows where they were left, the link’s at the call and at their top; a view in another place opens at its top beside the list', { tag: '@persist' }, async ({ page, backendUrl, people, projects, collection, shell, dashboard }) => {
  const { view, reading, calls, open } = await loaded({ page, backendUrl, people, projects, collection, shell, dashboard });
  await open(`${reading}&call=${calls[4]}`);
  const { reader } = dashboard;
  await expectMarked(dashboard, 'Call 5', calls[4]);
  stands(await beginsAt(dashboard, 'Call 5'), 0);
  expect(await dashboard.scrollTop()).toBe(0);
  expect(await dashboard.rowInSight(dashboard.callRow(calls[4]))).toBe(false);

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

  // The drawer wider, more wraps over the rows as it opens, which stand where All was pressed.
  await dragLine(page, dashboard.drawerDivider, -400);
  await dashboard.drawerClose.click();
  await expect(dashboard.drawer).toHaveCount(0);
  const topOfAll = () => dashboard.all.evaluate((all) => all.firstElementChild!.getBoundingClientRect().top);
  const over = () => dashboard.rowsChart.evaluate((chart) => (chart as Element).getBoundingClientRect().top + chart.closest('.dash-main')!.scrollTop);
  const [stood, height] = [await topOfAll(), await over()];
  await dashboard.all.click();
  await expect(dashboard.drawerItems).not.toHaveCount(0);
  expect(await over()).toBeGreaterThan(height);
  stands(await topOfAll(), stood);
  expect(await dashboard.scrollTop()).toBeGreaterThan(0);

  // As many rows, of another time.
  await dashboard.go(dashboardAddress(`${view.replace('t=all', 't=c,2020-01-01,')}&d=items`));
  await expect.poll(() => dashboard.scrollTop()).toBe(0);
  await dashboard.settled();
  expect(await dashboard.scrollTop()).toBe(0);
  await expect(dashboard.rows).toHaveCount(16);
});

test('A reload finds the rows where they were left also as the quick filters take another line over them', { tag: '@persist' }, async ({ page, backendUrl, people, projects, collection, shell, dashboard }) => {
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
