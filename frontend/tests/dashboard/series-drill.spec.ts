/**
 * A click on a series (F163.3): over time a week or a day sets the view's time to itself and steps the
 * grain down, a weekday or an hour is kept in a chip on rows; in order a point drills into its value
 * as its row does, and in any series an item's dot into the item, both landing on rows, By what the
 * answer says it opens, the level named as the point was; a step back up brings the series back. Each
 * is a new entry. A series that is not the view's any more, the next one on its way, leads nowhere.
 * The rules themselves are src/lib/dashboard/scope.test.ts's. The figures are the tally's (`TALLY`), on two projects
 * of the spec's own.
 */

import type { Page } from '@playwright/test';
import type { components } from '@/lib/api/generated/types';
import { test, expect } from '../support/fixtures';
import { TALLY, type Collection } from '../support/collection';
import { makeUnique } from '../support/helpers';
import { slowNetwork } from '../support/network';
import { dashboardAddress, type DashboardPage } from '../support/page-objects/dashboard-page';
import type { People } from '../support/people';
import { projectAddress, type Projects } from '../support/projects';
import { setDesktopViewport } from '../support/screen';

type Series = components['schemas']['SeriesResponseSchema.7edbcdf'];

/** The tally loaded on two projects of the person's, and the chip that keeps them. */
async function tally(people: People, projects: Projects, collection: Collection) {
  const me = await people.signIn();
  const ids: string[] = [];
  for (const name of ['Recipes', 'Bikes']) ids.push(await projects.make({ name: makeUnique(name), members: [me.handle!] }));
  await collection.loadScenario('tally', { 'recipe-box': ids[0], 'bike-log': ids[1] });
  return { project: ids[0], chip: `c=project:${[...ids].sort().join(',')}` };
}

async function answered(page: Page, backendUrl: string, state: string): Promise<Series> {
  const response = await page.request.get(`${backendUrl}/api/dashboard/series`, { params: { state } });
  expect(response.status(), await response.text()).toBe(200);
  return (await response.json()) as Series;
}

const historyLength = (page: Page) => page.evaluate(() => history.length);

/** The state the address names, its tab's id read off. */
const stateOf = (page: Page) => decodeURIComponent(new URL(page.url()).hash.replace(/^#dash\/[^/=]+\//, ''));

/** The spot of a series' `count` points' point `index`, 10 px over the axis, on no item's dot. */
async function spotOf(dashboard: DashboardPage, index: number, count: number) {
  const { x, y, width, height } = (await dashboard.seriesSurface.boundingBox())!;
  return [x + ((index + 0.5) * width) / count, y + height - 10] as const;
}

test('a week sets the time to itself by the day, a day by the hour, an hour is kept on rows, each a new entry', { tag: '@core' }, async ({
  page,
  backendUrl,
  people,
  projects,
  collection,
  shell,
  dashboard,
}) => {
  const { project, chip } = await tally(people, projects, collection);
  const rest = `m=calls.count&${chip}`;
  const state = `t=all&by=project&p=time,qweek&${rest}&col=none`;
  await shell.open(`${projectAddress(project)}${dashboardAddress(state)}`);
  await dashboard.settled();
  await expect(dashboard.seriesCaption).toHaveText('Quota week');
  const weeks = await answered(page, backendUrl, state);
  const entries = await historyLength(page);

  await page.mouse.click(...(await spotOf(dashboard, weeks.points.length - 1, weeks.points.length)));

  await expect(dashboard.seriesCaption).toHaveText('Day');
  await expect(dashboard.tip).toBeHidden();
  const byDay = `t=wk,${String(weeks.points.at(-1)!.key)}&by=project&p=time,day&${rest}&col=none`;
  expect(stateOf(page)).toBe(byDay);
  expect(await historyLength(page)).toBe(entries + 1);
  const days = await answered(page, backendUrl, byDay);
  expect(days.points.reduce((sum, point) => sum + point.values[0]!, 0)).toBe(TALLY.calls);

  await page.mouse.click(...(await spotOf(dashboard, 0, days.points.length)));

  await expect(dashboard.seriesCaption).toHaveText('Hour of day');
  const day = String(days.points[0].key);
  const byHour = `t=c,${day},${day}&by=project&p=time,hod&${rest}&col=none`;
  expect(stateOf(page)).toBe(byHour);
  const hours = await answered(page, backendUrl, byHour);

  await page.mouse.click(...(await spotOf(dashboard, 0, hours.points.length)));

  await expect(dashboard.rows).not.toHaveCount(0);
  const hour = Number(hours.points[0].key);
  expect(stateOf(page)).toBe(`t=c,${day},${day}&by=project&${rest}&c=hod:${hour}&col=none`);
  await expect(dashboard.chipWords(dashboard.chips.last())).toHaveText(`Hour of day: ${String(hour).padStart(2, '0')}:00`);
  await expect(dashboard.all).toContainText(String(hours.points[0].values[0]));
  expect(await historyLength(page)).toBe(entries + 3);
  // Read cold, the chip says its hour with no lookup.
  await page.reload();
  await expect(dashboard.chipWords(dashboard.chips.last())).toHaveText(`Hour of day: ${String(hour).padStart(2, '0')}:00`);
});

test('a point in order drills into its value as its row does, on rows, the path naming it; a step back up brings the series back', async ({
  page,
  backendUrl,
  people,
  projects,
  collection,
  shell,
  dashboard,
}) => {
  const { project, chip } = await tally(people, projects, collection);
  const state = `t=all&by=psession&p=order&m=cost.sum&${chip}&col=none`;
  await shell.open(`${projectAddress(project)}${dashboardAddress(state)}`);
  await dashboard.settled();
  await expect(dashboard.seriesPanels).toHaveCount(1);
  const { points } = await answered(page, backendUrl, state);
  const at = points.findIndex((point) => point.label === '#2 Sort the spices');
  const spot = await spotOf(dashboard, at, points.length);
  await page.mouse.move(...spot);
  await expect(dashboard.tipHeads.first()).toHaveText('#2 Sort the spices');
  const lookups = dashboard.dashboardReads();

  await page.mouse.click(...spot);

  await expect(dashboard.labels).toHaveText(['Turn 1 · brief', 'Turn 2 · continuation']);
  expect(stateOf(page)).toBe(`t=all&by=pturn&m=cost.sum&dr=psession:${String(points[at].key)}@session_start&${chip}&col=none`);
  await expect(dashboard.pathValues).toHaveText(['#2 Sort the spices']);
  // The point's name is the level's: none is looked up.
  expect(lookups().filter((read) => read.startsWith('/api/dashboard/values') && read.endsWith(' psession'))).toEqual([]);

  await dashboard.pathSegments.first().click();

  await expect(dashboard.seriesCaption).toHaveText('Pilot session, in the order created →');
  expect(stateOf(page)).toBe(state);
});

test('an item’s dot drills into the item, whatever the view is by, and a step back up brings the series back as it was', async ({
  page,
  people,
  projects,
  collection,
  shell,
  dashboard,
  backendUrl,
}) => {
  await setDesktopViewport(page, { width: 1280, height: 900 });
  const { project, chip } = await tally(people, projects, collection);
  const state = `t=all&by=project&p=time,qweek&m=cost.median.pturn&${chip}&col=none`;
  await shell.open(`${projectAddress(project)}${dashboardAddress(state)}`);
  await dashboard.settled();
  await expect(dashboard.seriesPanels).toHaveCount(1);
  const { measures, points } = await answered(page, backendUrl, state);
  expect(points).toHaveLength(1);
  const dots = measures[0].dots!;
  expect(dots).toHaveLength(TALLY.turns);
  const at = dots.findIndex((dot) => dot.label === 'Turn 2 · continuation');
  const surface = (await dashboard.seriesSurface.boundingBox())!;
  const scale = await dashboard.seriesPanel(0).scale.evaluateAll((texts) => texts.map((text) => Number(text.getAttribute('y')) - 4));
  const svg = (await dashboard.series.boundingBox())!;
  const largest = Math.max(...dots.map((dot) => dot.value));
  const spot = [
    surface.x + surface.width * (0.12 + (0.76 * (at + 0.5)) / dots.length),
    svg.y + scale[0] - ((scale[0] - scale[2]) * dots[at].value) / largest,
  ] as const;
  await page.mouse.move(...spot);
  await expect(dashboard.tipHeads.last()).toHaveText(/^Turn 2 · continuation — /);

  await page.mouse.click(...spot);

  await expect(dashboard.pathValues).toHaveText(['Turn 2 · continuation']);
  expect(stateOf(page)).toBe(`t=all&by=conversation&m=cost.median.pturn&dr=pturn:${String(dots[at].key)}@qweek&${chip}&col=none`);
  await expect(dashboard.rows).not.toHaveCount(0);

  await dashboard.pathSegments.first().click();

  await expect(dashboard.seriesPanels).toHaveCount(1);
  expect(stateOf(page)).toBe(state);
});

test('a series that the next one is on its way for leads nowhere', async ({ page, people, projects, collection, shell, dashboard }) => {
  const { project, chip } = await tally(people, projects, collection);
  await shell.open(`${projectAddress(project)}${dashboardAddress(`t=all&by=project&p=time,qweek&m=calls.count&${chip}&col=none`)}`);
  await dashboard.settled();
  await expect(dashboard.seriesCaption).toHaveText('Quota week');
  const restore = await slowNetwork(page, 2000);
  await dashboard.grain('Hour').click();
  await expect(dashboard.card).toHaveAttribute('aria-busy', 'true');
  const state = stateOf(page);
  const spot = await spotOf(dashboard, 0, 1);
  await page.mouse.move(...spot);
  await expect(dashboard.tip).toBeVisible();
  await expect(dashboard.tip).not.toContainText('A click');

  await page.mouse.click(...spot);

  expect(stateOf(page)).toBe(state);
  await restore();
  await expect(dashboard.seriesCaption).toHaveText('Hour of day');
  expect(stateOf(page)).toBe(state);
});
