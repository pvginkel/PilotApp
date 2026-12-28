/**
 * A view in order and over time on the real stack (F163.3, F164.1): a view of Pilot's own that opens as a
 * series, which draws and says what the server answers it; the way over the presentations and the grains,
 * each pick a new entry, back to the rows in the sort they had; and the series' read, a query of its own,
 * asked with no rows, keyed without the look, read again on the walk's event, held by a tab out of sight,
 * the table it follows drawn while it is on its way (F160.6). What a series draws of an answer is
 * src/components/dashboard/series-chart.browser.test.tsx's, its panels' titles
 * src/hooks/use-measure-heads-series.browser.test.tsx's, the presentation's control
 * src/components/dashboard/card-head.browser.test.tsx's, and the geometry
 * src/lib/dashboard/series-layout.test.ts's. The figures are the tally's (`TALLY`), on projects of the
 * spec's own.
 */

import type { Locator, Page } from '@playwright/test';
import type { components } from '@/lib/api/generated/types';
import { figure } from '@/lib/dashboard/figures';
import { test, expect } from '../support/fixtures';
import { TALLY, type Collection } from '../support/collection';
import { makeUnique } from '../support/helpers';
import { waitForSseEvent } from '../support/helpers/test-events';
import { holdAnswers, PageFetches } from '../support/network';
import { dashboardAddress } from '../support/page-objects/dashboard-page';
import type { People } from '../support/people';
import { projectAddress, type Projects } from '../support/projects';

type Series = components['schemas']['SeriesResponseSchema.7edbcdf'];

/** The tally loaded on two projects of the person's, the chip that keeps them, and its load on two more under the chip that keeps all four. */
async function load(people: People, projects: Projects, collection: Collection) {
  const me = await people.signIn();
  const ids: string[] = [];
  for (const name of ['Recipes', 'Bikes', 'Pantry', 'Rides']) ids.push(await projects.make({ name: makeUnique(name), members: [me.handle!] }));
  await collection.loadScenario('tally', { 'recipe-box': ids[0], 'bike-log': ids[1] });
  const chipOf = (kept: string[]) => `c=project:${[...kept].sort().join(',')}`;
  return {
    project: ids[0],
    chip: chipOf(ids.slice(0, 2)),
    four: chipOf(ids),
    more: () => collection.loadScenario('tally', { 'recipe-box': ids[2], 'bike-log': ids[3] }),
  };
}

const historyLength = (page: Page) => page.evaluate(() => history.length);

/** The state the address names, its tab's id read off. */
const stateOf = (page: Page) => decodeURIComponent(new URL(page.url()).hash.replace(/^#dash\/[^/=]+\//, ''));

const pressed = (buttons: Locator) => buttons.evaluateAll((all) => all.filter((button) => button.getAttribute('aria-pressed') === 'true').map((button) => button.textContent));

/** How many columns, or dots, the paths of `marks` draw, each from its own `M`. */
const drawn = (marks: Locator) => marks.evaluateAll((paths) => paths.map((path) => path.getAttribute('d')!.split('M').length - 1));

/** The series of `state` as the server answers it. */
async function answered(page: Page, backendUrl: string, state: string): Promise<Series> {
  const response = await page.request.get(`${backendUrl}/api/dashboard/series`, { params: { state } });
  expect(response.status(), await response.text()).toBe(200);
  return (await response.json()) as Series;
}

test.describe('A view over time', () => {
  test('is what Pilot’s own Where the week went opens as: the cost and the overhead by the week, colored by source, its series asked and no rows, drawn and said as it is answered', { tag: ['@core', '@wire'] }, async ({
    page,
    backendUrl,
    people,
    projects,
    shell,
    dashboard,
  }) => {
    const me = await people.signIn();
    const project = await projects.make({ name: makeUnique('Recipes'), members: [me.handle!] });
    const [series, rows] = [dashboard.seriesReads(), dashboard.rowsReads()];
    await shell.open(`${projectAddress(project)}#dash`);
    await dashboard.view(dashboard.systemViews, 'Where the week went').getByTestId('dashboard.panel.view.open').click();

    await expect(dashboard.series).toBeVisible();
    await expect(dashboard.seriesPanels).toHaveCount(2);
    await expect(dashboard.measureHeadings).toHaveText(['Cost', 'Overhead ratio']);
    await expect(dashboard.seriesCaption).toHaveText('Quota week');
    await expect(dashboard.legend.locator('.lbl')).toHaveText('Source, by Cost');
    await expect(dashboard.legendValues).not.toHaveCount(0);
    expect(await pressed(dashboard.presentation)).toEqual(['Over time']);
    expect(await pressed(dashboard.grains)).toEqual(['Week']);
    await expect(dashboard.rows).toHaveCount(0);
    // Under the dev server's StrictMode a first read is cancelled as its mount is undone, and sent again.
    expect([...new Set(series())]).toEqual(['t=l8&by=project&p=time,qweek&m=cost.sum&m=r:overhead&col=source']);
    expect(rows()).toEqual([]);

    const answer = await answered(page, backendUrl, series()[0]);
    const { columns, scale } = dashboard.seriesPanel(0);
    // A path a source, with a column in each week that holds cost of it.
    const weeks = answer.color!.values.map((_, source) => answer.points.filter((point) => point.split![0]![source] > 0).length);
    expect(await drawn(columns)).toEqual(weeks.filter((count) => count > 0));
    const usd = (value: number | null) => figure('usd', value);
    await expect(scale.last()).toHaveText(usd(Math.max(...answer.points.map((point) => point.values[0]!))));
    // The ratio's dots, a week each, in the hue of the source that cost the most in it.
    const dots = answer.points.filter((point) => point.values[1] !== null).map((point) => point.color!);
    expect(await drawn(dashboard.seriesPanel(1).dots)).toEqual([...new Set(dots)].sort((a, b) => a - b).map((source) => dots.filter((each) => each === source).length));
    const { median, over } = answer.measures[0];
    await expect(dashboard.seriesSaid.first()).toHaveText(`All ${usd(answer.all.values[0])} · ${median === null ? 'no median' : `median ${usd(median)} over ${over}`}`);
  });
});

test('The presentation’s control turns the view in order, over time, by the week, then by the grain picked, each a new entry, and back to rows in the sort they had', { tag: '@flow' }, async ({
  page,
  people,
  projects,
  collection,
  shell,
  dashboard,
}) => {
  const { project, chip } = await load(people, projects, collection);
  const rest = `m=cost.sum&m=calls.count&${chip}&col=none`;
  await shell.open(`${projectAddress(project)}${dashboardAddress(`t=all&by=pturn&${rest}`)}`);
  await expect(dashboard.labels).toHaveCount(TALLY.turns);
  // By Calls the largest first, another order than the one by the cost they open in.
  const turns = () => dashboard.rows.evaluateAll((rows) => rows.map((row) => row.getAttribute('data-key')));
  const byCost = await turns();
  await dashboard.measure('Calls').sort.click();
  await expect.poll(turns).not.toEqual(byCost);
  const byCalls = await turns();
  expect(byCalls).toHaveLength(TALLY.turns);
  const entries = await historyLength(page);

  await dashboard.orderPresentation.click();

  await expect(dashboard.seriesCaption).toHaveText('Pilot turn, in the order sent →');
  expect(stateOf(page)).toBe(`t=all&by=pturn&p=order&${rest}`);
  expect(await historyLength(page)).toBe(entries + 1);
  expect(await drawn(dashboard.seriesPanel(0).columns)).toEqual([TALLY.turns]);
  await expect(dashboard.seriesSaid.first()).toHaveText(/ · band withheld: 5 Pilot turns, drawn from the 16th on$/);

  await dashboard.timePresentation.click();

  await expect(dashboard.seriesCaption).toHaveText('Quota week');
  expect(stateOf(page)).toBe(`t=all&by=pturn&p=time,qweek&${rest}`);
  expect(await historyLength(page)).toBe(entries + 2);

  await dashboard.grain('Hour').click();

  await expect(dashboard.seriesCaption).toHaveText('Hour of day');
  expect(stateOf(page)).toBe(`t=all&by=pturn&p=time,hod&${rest}`);
  expect(await historyLength(page)).toBe(entries + 3);

  await dashboard.rowsPresentation.click();

  await expect.poll(turns).toEqual(byCalls);
  expect(stateOf(page)).toBe(`t=all&by=pturn&${rest}&o=desc,calls.count`);
  expect(await historyLength(page)).toBe(entries + 4);
});

test.describe('A series’ read', () => {
  const isSeries = (path: string) => path === '/api/dashboard/series';

  test('is its own, keyed without the look: a look asks nothing, the walk’s event reads it again in place, a tab out of sight holds it, and no rows are asked', { tag: '@cache' }, async ({
    page,
    people,
    projects,
    collection,
    shell,
    dashboard,
    deploymentSse,
  }) => {
    const { project, four, more } = await load(people, projects, collection);
    const state = `t=all&by=pturn&p=order&m=cost.sum&${four}&col=none`;
    const fetches = new PageFetches(page);
    const rows = dashboard.rowsReads();
    await shell.open(`${projectAddress(project)}${dashboardAddress(state)}`);
    await deploymentSse.ensureConnected();
    await expect(dashboard.seriesPanels).toHaveCount(1);
    await fetches.landed();
    const series = dashboard.seriesAnswered();

    await dashboard.go(dashboardAddress(`${state}&rel=1&dw=med:off`));
    await expect(dashboard.relative).toHaveAttribute('aria-pressed', 'true');
    await page.evaluate(() => undefined);
    expect(series()).toEqual([]);

    await more();
    const heard = waitForSseEvent(page, { streamId: 'collection_changed', phase: 'message', event: 'collection_changed' });
    expect((await collection.walk()).announced).toBe(true);
    await heard;
    await expect.poll(() => drawn(dashboard.seriesPanel(0).columns)).toEqual([TALLY.turns * 2]);
    expect(series()).toEqual([state]);

    // A second tab, and the walk's event under it: the series held, read again as its tab is brought back.
    await dashboard.newView.click();
    await expect(dashboard.panel).toBeVisible();
    await dashboard.lineTab('Pilot turn').click();
    await expect(dashboard.seriesPanels).toHaveCount(1);
    await page.evaluate(() => undefined);
    expect(series()).toEqual([state]);
    await dashboard.newView.click();
    await expect(dashboard.panel).toBeVisible();
    await more();
    const heardAgain = waitForSseEvent(page, { streamId: 'collection_changed', phase: 'message', event: 'collection_changed' });
    expect((await collection.walk()).announced).toBe(true);
    await heardAgain;
    await page.evaluate(() => undefined);
    expect(series()).toEqual([state]);
    await dashboard.lineTab('Pilot turn').click();
    await expect.poll(() => series()).toEqual([state, state]);
    await fetches.landed();
    expect(rows()).toEqual([]);
  });

  test('on its way leaves the table it follows drawn, as a table, until it has come', { tag: '@cache' }, async ({ page, people, projects, collection, shell, dashboard }) => {
    const { project, chip } = await load(people, projects, collection);
    const state = `t=all&by=pturn&p=table&m=cost.sum&${chip}&col=none`;
    await shell.open(`${projectAddress(project)}${dashboardAddress(state)}`);
    await expect(dashboard.tableRows).toHaveCount(TALLY.turns);
    const land = await holdAnswers(page, '*://*:*/api/dashboard/series?*');
    const asked = page.waitForRequest((request) => isSeries(new URL(request.url()).pathname));

    await dashboard.orderPresentation.click();

    await asked;
    await expect(dashboard.card).toHaveAttribute('aria-busy', 'true');
    await expect(dashboard.tableRows).toHaveCount(TALLY.turns);
    await expect(dashboard.rows).toHaveCount(0);
    await land();
    await expect(dashboard.seriesPanels).toHaveCount(1);
    await expect(dashboard.table).toHaveCount(0);
  });
});
