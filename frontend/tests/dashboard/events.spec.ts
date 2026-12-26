/**
 * The events under a series on a line (F164.6): a strip under the axis marks each point that holds an
 * event drawn, an error's in the danger colour, and the pointer's panel counts the point's by kind. They
 * are a read of their own, asked once the series stands: while it is on its way the series is drawn and
 * works, the strip's room kept, and a view that goes elsewhere cancels it; one that fails leaves the
 * strip out, says so under the chart, in Options and in the banner, whose Retry brings it. Options has a
 * switch per kind (F164.2), its sign and its count in view, the errors first and alone on until chosen,
 * each change in place of the entry and asking nothing. The strip and the counts are of the points in
 * view, a walk reads them again in place, and they are kept as long as their tab (F160.6). The rules'
 * own spec is `events-rules.spec.ts`. The figures are the weeks', six errors on five of their twenty
 * days, and the tally's, on projects of the spec's own.
 */

import type { Locator, Page, Request } from '@playwright/test';
import type { components } from '@/lib/api/generated/types';
import { test, expect } from '../support/fixtures';
import type { Collection } from '../support/collection';
import { NONE_LEFT } from '../support/dashboard-bounds';
import { expectConsoleError, makeUnique } from '../support/helpers';
import { waitForSseEvent } from '../support/helpers/test-events';
import { slowNetwork } from '../support/network';
import { dashboardAddress, type DashboardPage } from '../support/page-objects/dashboard-page';
import type { People } from '../support/people';
import { projectAddress, type Projects } from '../support/projects';
import { setDesktopViewport } from '../support/screen';

type Strip = components['schemas']['StripResponseSchema.7edbcdf'];
type Series = components['schemas']['SeriesResponseSchema.7edbcdf'];

const EVENTS = '/api/dashboard/series/events';

const TALL = { width: 1500, height: 1100 };

/** The days of the weeks that hold work; those that hold an error, by their places, and one that holds none, a denied tool use among its others. */
const DAYS = 20;
const ERRORS = [3, 7, 9, 12, 19];
const DENIED = 4;

/** The scenario loaded on two projects of the person's, and the chip that keeps them; `more` loads the tally on two more, under the chip `four` that keeps them all. */
async function load(people: People, projects: Projects, collection: Collection, scenario: 'tally' | 'weeks') {
  const me = await people.signIn();
  const ids: string[] = [];
  for (const name of ['Recipes', 'Bikes', 'Pantry', 'Rides']) ids.push(await projects.make({ name: makeUnique(name), members: [me.handle!] }));
  await collection.loadScenario(scenario, { 'recipe-box': ids[0], 'bike-log': ids[1] });
  const chipOf = (kept: string[]) => `c=project:${[...kept].sort().join(',')}`;
  return { project: ids[0], chip: chipOf(ids.slice(0, 2)), four: chipOf(ids), more: () => collection.loadScenario('tally', { 'recipe-box': ids[2], 'bike-log': ids[3] }) };
}

async function answered(page: Page, backendUrl: string, state: string): Promise<Strip> {
  const response = await page.request.get(`${backendUrl}${EVENTS}`, { params: { state } });
  expect(response.status(), await response.text()).toBe(200);
  return (await response.json()) as Strip;
}

/** The state the address names, its tab's id read off. */
const stateOf = (page: Page) => decodeURIComponent(new URL(page.url()).hash.replace(/^#dash\/[^/=]+\//, ''));

const box = async (locator: Locator) => (await locator.boundingBox())!;

/** The places on an axis of `count` points of the cells of `path`, none where there is no such path. */
async function placesOf(dashboard: DashboardPage, path: Locator, count: number): Promise<number[]> {
  if ((await path.count()) === 0) return [];
  const { width } = await box(dashboard.seriesSurface);
  const d = (await path.getAttribute('d'))!;
  return Array.from(d.matchAll(/M([\d.]+),[\d.]+h([\d.]+)/g), ([, x, wide]) => Math.floor(((Number(x) + Number(wide) / 2 - 74) / width) * count));
}

/** The paths the page asks the dashboard of from the call on, each with its state; read by the answer. */
function asked(page: Page): () => [string, string][] {
  const reads: [string, string][] = [];
  page.on('request', (request) => {
    const url = new URL(request.url());
    if ([EVENTS, '/api/dashboard/series', '/api/dashboard/address'].includes(url.pathname)) reads.push([url.pathname, url.searchParams.get('state') ?? '']);
  });
  return () => reads;
}

const isEvents = (request: Request) => new URL(request.url()).pathname === EVENTS;

test.describe('The strip under a series', () => {
  test('marks the days that hold an error in the danger colour, and once others are chosen theirs beside them; the pointer counts a day’s by kind, the errors first', { tag: '@core' }, async ({
    page,
    backendUrl,
    people,
    projects,
    collection,
    shell,
    dashboard,
  }) => {
    await setDesktopViewport(page, TALL);
    const { project, chip } = await load(people, projects, collection, 'weeks');
    const state = `t=all&by=project&p=time,day&m=cost.sum&${chip}&col=none`;
    await shell.open(`${projectAddress(project)}${dashboardAddress(state)}`);
    await dashboard.settled();
    const { kinds, buckets } = await answered(page, backendUrl, state);

    await expect(dashboard.eventStrip).toHaveCount(1);
    expect(await placesOf(dashboard, dashboard.errorCells, DAYS)).toEqual(ERRORS);
    await expect(dashboard.eventCells).toHaveCount(0);
    await expect(dashboard.noEvents).toHaveCount(0);

    // On the strip itself, over the third week's Monday: two errors, and a wait beside them.
    const surface = await box(dashboard.seriesSurface);
    const strip = await box(dashboard.errorCells);
    expect(strip.y).toBeGreaterThan(surface.y);
    expect(strip.y + strip.height).toBeLessThan(surface.y + surface.height);
    const over = (place: number) => [Math.round(surface.x + ((place + 0.5) * surface.width) / DAYS), Math.round(strip.y + strip.height / 2)] as const;
    await page.mouse.move(...over(12));
    await expect(dashboard.cross).toHaveCount(1);
    // A version was first seen that day too.
    await expect(dashboard.tipHeads).toHaveText([/^Mon /, /^\d+ events$/, 'A marker']);
    const lines = await dashboard.tipLines();
    const named = lines.slice(1, lines.indexOf('A click sets the time to it'));
    const bucket = buckets.find(({ errors }) => errors === 2)!;
    expect(named).toEqual(kinds.flatMap(({ label, is_error }, at) => (bucket.counts[at] === 0 ? [] : [is_error ? `${label}: ${bucket.counts[at]}` : `(${label}: ${bucket.counts[at]})`])));
    expect(named.slice(0, 2).sort()).toEqual([expect.stringMatching(/: 1$/), expect.stringMatching(/: 1$/)]);
    expect(named.length).toBeGreaterThan(2);

    // The denied tool use drawn too: a day with no error of its own takes the other colour.
    await page.mouse.move(0, 0);
    await dashboard.options.click();
    await dashboard.option('event.denied').click();
    await expect(dashboard.eventCells).toHaveCount(1);
    expect(await placesOf(dashboard, dashboard.eventCells, DAYS)).toEqual([DENIED]);
    expect(await placesOf(dashboard, dashboard.errorCells, DAYS)).toEqual(ERRORS);
    const colors = await Promise.all([dashboard.errorCells, dashboard.eventCells].map((cells) => cells.evaluate((path) => getComputedStyle(path).fill)));
    expect(new Set(colors).size).toBe(2);
  });

  test('stands in order too, and under no weekday’s or hour’s axis, which asks for no events; with none in the scope it says so', async ({ page, backendUrl, people, projects, collection, shell, dashboard }) => {
    const { project, chip } = await load(people, projects, collection, 'weeks');
    const reads = asked(page);
    await shell.open(`${projectAddress(project)}${dashboardAddress(`t=all&by=project&p=time,weekday&m=cost.sum&${chip}&col=none`)}`);
    await dashboard.settled();
    await expect(dashboard.seriesPanels).toHaveCount(1);
    await expect(dashboard.eventStrip).toHaveCount(0);
    await dashboard.options.click();
    await expect(dashboard.optionGroup('Markers')).toHaveCount(0);
    for (const heading of ['Events', 'Error events', 'Other events'] as const) await expect(dashboard.optionGroup(heading)).toHaveCount(0);
    await page.keyboard.press('Escape');
    expect(reads().filter(([path]) => path === EVENTS)).toEqual([]);

    await dashboard.go(dashboardAddress(`t=all&by=pturn&p=order&m=cost.sum&${chip}&col=none`));
    await expect(dashboard.eventStrip).toHaveCount(1);
    // Each error in a turn of its own.
    await expect(dashboard.seriesCaption).toHaveText(/ →$/);
    expect(await placesOf(dashboard, dashboard.errorCells, 204)).toHaveLength(6);

    // Two of the weeks' days hold no event at all.
    const byDay = `t=all&by=project&p=time,day&m=cost.sum&${chip}&col=none`;
    const { points } = (await (await page.request.get(`${backendUrl}/api/dashboard/series`, { params: { state: byDay } })).json()) as Series;
    const { buckets } = await answered(page, backendUrl, byDay);
    const quiet = points.map((point) => point.key).filter((key) => !buckets.some((bucket) => bucket.key === key));
    expect(quiet).toHaveLength(2);
    await dashboard.go(dashboardAddress(byDay.replace('t=all', `t=c,${quiet[0]},${quiet[0]}`)));
    await expect(dashboard.noEvents).toHaveText('No events in this scope');
    await expect(dashboard.seriesNames).toHaveCount(1);
    await expect(dashboard.eventStrip.locator('.evtrack')).toHaveCount(0);
    await dashboard.options.click();
    for (const heading of ['Error events', 'Other events'] as const) await expect(dashboard.optionGroup(heading)).toHaveText(`${heading}None in this scope`);
  });

  test('is a read of its own, which the series never waits for: until it comes its room is kept, Options says it is on its way, and the chart is read and zoomed', async ({
    page,
    people,
    projects,
    collection,
    shell,
    dashboard,
    dashboardBounds,
  }) => {
    await page.clock.install();
    await setDesktopViewport(page, TALL);
    const { project, chip } = await load(people, projects, collection, 'weeks');
    const state = `t=all&by=project&p=time,day&m=cost.sum&${chip}&col=none`;
    await dashboardBounds.set({ strip: 'held' });
    const reads = asked(page);

    await shell.open(`${projectAddress(project)}${dashboardAddress(state)}`);

    await expect(dashboard.seriesPanels).toHaveCount(1);
    await expect(dashboard.series).toHaveAttribute('aria-busy', 'true');
    // Asked after the series, by what it reads alone.
    await expect.poll(() => [...new Set(reads().map(([path]) => path))]).toEqual(['/api/dashboard/address', '/api/dashboard/series', EVENTS]);
    expect(reads().at(-1)![1]).toBe(`t=all&by=project&p=time,day&${chip}`);
    await expect(dashboard.eventStrip).toHaveCount(0);
    const { height } = await box(dashboard.series);
    const { y } = await box(dashboard.seriesCaption);

    // Under way for longer than any other request may be: no tint of a slow connection takes the presses.
    await page.clock.fastForward('00:09');
    await dashboard.options.click();
    await expect(dashboard.optionGroup('Events')).toHaveText(/The events are on their way…$/);
    await page.keyboard.press('Escape');
    await dashboard.windowTool('in').click();
    await expect(dashboard.inViewWords).toHaveText(/ · 10 of 20 days \(zoomed\)$/);
    const surface = await box(dashboard.seriesSurface);
    // Over the strip's room, at the second week's Monday, which holds an error.
    await page.mouse.move(surface.x + 2.5 * (surface.width / 10), surface.y + surface.height - 5);
    await expect(dashboard.tipHeads).toHaveText([/^Mon /]);

    await dashboardBounds.set({});

    await expect(dashboard.eventStrip).toHaveCount(1);
    await expect(dashboard.series).toHaveAttribute('aria-busy', 'false');
    // Under a pointer that stands still.
    await expect(dashboard.tipHeads).toHaveText([/^Mon /, / events?$/]);
    expect(await placesOf(dashboard, dashboard.errorCells, 10)).toEqual([2, 4, 7]);
    expect((await box(dashboard.series)).height).toBe(height);
    expect((await box(dashboard.seriesCaption)).y).toBe(y);
    expect(reads().filter(([path]) => path === EVENTS)).toHaveLength(1);
  });

  test('still on its way as the view goes to other points is cancelled, before their series has come', async ({ page, people, projects, collection, shell, dashboard, dashboardBounds }) => {
    const { project, chip } = await load(people, projects, collection, 'weeks');
    await dashboardBounds.set({ strip: 'held' });
    const underWay = page.waitForRequest(isEvents);
    await shell.open(`${projectAddress(project)}${dashboardAddress(`t=all&by=project&p=time,day&m=cost.sum&${chip}&col=none`)}`);
    await underWay;
    await expect(dashboard.quickFilter('Cache misses').count).toHaveText('17');
    const log: string[] = [];
    page.on('requestfailed', (request) => isEvents(request) && log.push(`the events: ${request.failure()?.errorText}`));
    page.on('requestfinished', (request) => new URL(request.url()).pathname === '/api/dashboard/series' && log.push('the series'));
    const restore = await slowNetwork(page, 1000);

    await dashboard.grain('Week').click();

    await expect.poll(() => log).toEqual(['the events: net::ERR_ABORTED', 'the series']);
    await restore();
    await dashboardBounds.set({});
    await expect.poll(() => placesOf(dashboard, dashboard.errorCells, 4)).toEqual([0, 1, 2, 3]);
  });

  test('that fails is left out, the chart drawn without it: a line under it, Options and the banner say so, and Retry brings it', async ({ page, people, projects, collection, shell, dashboard, dashboardBounds }) => {
    await setDesktopViewport(page, TALL);
    const { project, chip } = await load(people, projects, collection, 'weeks');
    await expectConsoleError(page, /409/);
    await dashboardBounds.set({ strip: 'refused' });

    await shell.open(`${projectAddress(project)}${dashboardAddress(`t=all&by=project&p=time,day&m=cost.sum&${chip}&col=none`)}`);

    await expect(dashboard.eventsFailed).toHaveText('The events did not load: the chart is drawn without them');
    await expect(dashboard.seriesPanels).toHaveCount(1);
    await expect(dashboard.bannerText).toContainText("ran past the engine's timeout");
    await expect(dashboard.eventStrip).toHaveCount(0);
    await expect(dashboard.series).toHaveAttribute('aria-busy', 'false');
    const without = (await box(dashboard.series)).height;
    await dashboard.options.click();
    await expect(dashboard.optionGroup('Events')).toHaveText(/The events did not load: the chart is drawn without them$/);
    await page.keyboard.press('Escape');

    await dashboardBounds.set({});
    await dashboard.retry.click();

    await expect(dashboard.eventStrip).toHaveCount(1);
    expect(await placesOf(dashboard, dashboard.errorCells, DAYS)).toEqual(ERRORS);
    await expect(dashboard.eventsFailed).toHaveCount(0);
    await expect(dashboard.banner).toHaveCount(0);
    expect((await box(dashboard.series)).height).toBe(without + 14);
  });
});

test.describe('The kinds of event in Options', () => {
  test('have a switch each, with their sign and their count in view, the errors first and alone on; a change takes the entry in place and asks nothing, and a reload brings it back', async ({
    page,
    backendUrl,
    people,
    projects,
    collection,
    shell,
    dashboard,
  }) => {
    await setDesktopViewport(page, TALL);
    const { project, chip } = await load(people, projects, collection, 'weeks');
    const state = `t=all&by=project&p=time,day&m=cost.sum&${chip}&col=none`;
    await shell.open(`${projectAddress(project)}${dashboardAddress(state)}`);
    await dashboard.settled();
    const { kinds } = await answered(page, backendUrl, state);
    const named = (isError: boolean) => kinds.filter((kind) => kind.is_error === isError).map(({ label, total }) => `${label} ${total}`);
    const reads = dashboard.dashboardReads();
    const entries = await page.evaluate(() => history.length);

    await dashboard.options.click();

    expect(await dashboard.kindOptions('Error events')).toEqual(named(true));
    expect(await dashboard.kindOptions('Other events')).toEqual(named(false));
    expect((await box(dashboard.optionGroup('Error events'))).y).toBeLessThan((await box(dashboard.optionGroup('Other events'))).y);
    const on = (heading: 'Error events' | 'Other events') => dashboard.optionGroup(heading).getByRole('switch').evaluateAll((all) => all.map((each) => each.getAttribute('aria-checked')));
    expect(new Set(await on('Error events'))).toEqual(new Set(['true']));
    expect(new Set(await on('Other events'))).toEqual(new Set(['false']));
    await expect(dashboard.optionsPanel.getByTestId('dashboard.event-sign')).toHaveCount(kinds.length);
    // The labeller's own kind has the dot.
    await expect(dashboard.option('event.burnt').locator('.evglyph.dot')).toHaveCount(1);
    await expect(dashboard.optionsPanel.locator('.evglyph.dot')).toHaveCount(1);

    await dashboard.option('event.api_error').click();
    await dashboard.option('event.burnt').click();
    await dashboard.option('event.compaction').click();
    await dashboard.option('event.compaction').click();

    await expect(dashboard.option('event.compaction')).toHaveAttribute('aria-checked', 'false');
    // The third week's Monday holds another error; the other two that held one alone are none's now.
    expect(await placesOf(dashboard, dashboard.errorCells, DAYS)).toEqual([7, 9, 12]);
    expect(await placesOf(dashboard, dashboard.eventCells, DAYS)).toEqual([4, 5, 15]);
    const chosen = `${state}&ev=-api_error,burnt`;
    expect(stateOf(page)).toBe(chosen);
    expect(await page.evaluate(() => history.length)).toBe(entries);
    expect(reads()).toEqual([]);

    await page.reload();
    await dashboard.settled();
    expect(await placesOf(dashboard, dashboard.eventCells, DAYS)).toEqual([4, 5, 15]);
    await dashboard.options.click();
    await expect(dashboard.option('event.burnt')).toHaveAttribute('aria-checked', 'true');
    // What the chart draws by itself again is no choice.
    await dashboard.option('event.burnt').click();
    await dashboard.option('event.api_error').click();
    await expect.poll(() => stateOf(page)).toBe(state);
  });

  test('and the strip are of the points in view, and follow a drag under way; no change of a figure, of the color, of the band or of the window asks for them again', async ({ page, people, projects, collection, shell, dashboard }) => {
    await setDesktopViewport(page, TALL);
    const { project, chip } = await load(people, projects, collection, 'weeks');
    const state = `t=all&by=project&p=time,day&m=cost.sum&${chip}&col=none`;
    await shell.open(`${projectAddress(project)}${dashboardAddress(state)}`);
    await dashboard.settled();
    const reads = asked(page);
    const { x, y, width } = await box(dashboard.seriesSurface);
    const place = (at: number) => [Math.round(x + (at * width) / 10), Math.round(y + 120)] as const;
    await dashboard.windowTool('in').click();
    // The second and the third week.
    await expect(dashboard.inViewWords).toHaveText(/ · 10 of 20 days \(zoomed\)$/);
    expect(await placesOf(dashboard, dashboard.errorCells, 10)).toEqual([2, 4, 7]);

    await page.mouse.move(...place(8.5));
    await page.mouse.down({ button: 'right' });
    await page.mouse.move(...place(6.5), { steps: 4 });

    // Two days on, the button held still.
    await expect.poll(() => placesOf(dashboard, dashboard.errorCells, 10)).toEqual([0, 2, 5]);
    await page.mouse.up({ button: 'right' });
    await expect.poll(() => stateOf(page)).toMatch(/&z=/);
    await dashboard.options.click();
    await expect(dashboard.option('event.api_error').getByTestId('dashboard.options.event.api_error.count')).toHaveText('1');
    await expect(dashboard.option('event.hook_error').getByTestId('dashboard.options.event.hook_error.count')).toHaveText('1');
    await dashboard.bandReads.fill('5');
    await dashboard.bandReads.press('Enter');
    await dashboard.optionsClose.click();
    await expect.poll(() => reads().length).toBe(1);

    await dashboard.go(dashboardAddress(`t=all&by=project&p=time,day&m=calls.count&${chip}&col=source`));
    await expect(dashboard.legend).toBeVisible();
    await expect(dashboard.eventStrip).toHaveCount(1);
    expect(reads().filter(([path]) => path === EVENTS)).toEqual([]);

    // Another grain is another read.
    const read = page.waitForRequest(isEvents);
    await dashboard.grain('Week').click();
    await read;
    await expect.poll(() => placesOf(dashboard, dashboard.errorCells, 4)).toEqual([0, 1, 2, 3]);
  });

  test('are kept as long as their tab, past the five minutes a query no one reads is kept for: brought into view it draws them with every read refused', async ({ page, people, projects, collection, shell, dashboard, dashboardBounds }) => {
    await page.clock.install();
    const { project, chip } = await load(people, projects, collection, 'weeks');
    await shell.open(`${projectAddress(project)}${dashboardAddress(`t=all&by=project&p=time,day&m=cost.sum&${chip}&col=none`, 'bydays')}`);
    await expect(dashboard.eventStrip).toHaveCount(1);
    await dashboard.go(dashboardAddress(`t=all&by=project&m=cost.sum&${chip}`, 'byproj'));
    await expect(dashboard.rows).toHaveCount(2);

    await page.clock.fastForward('06:00');
    await expectConsoleError(page, /409/);
    await dashboardBounds.set({ timeout_seconds: NONE_LEFT });
    await dashboard.lineTabs.first().click();

    await expect(dashboard.seriesPanels).toHaveCount(1);
    expect(await placesOf(dashboard, dashboard.errorCells, DAYS)).toEqual(ERRORS);
    await expect(dashboard.eventsFailed).toHaveCount(0);
  });

  test('are read again in place on the walk’s event, the strip drawn until the new ones come', async ({ page, backendUrl, people, projects, collection, shell, dashboard, dashboardBounds, deploymentSse }) => {
    await setDesktopViewport(page, TALL);
    const { project, four, more } = await load(people, projects, collection, 'tally');
    const state = `t=all&by=project&p=time,qweek&m=cost.sum&${four}&col=none`;
    await shell.open(`${projectAddress(project)}${dashboardAddress(state)}`);
    await deploymentSse.ensureConnected();
    await dashboard.settled();
    await dashboard.options.click();
    const before = (await answered(page, backendUrl, state)).kinds;
    const count = dashboard.option('event.cache_miss').getByTestId('dashboard.options.event.cache_miss.count');
    const misses = before.find((kind) => kind.key === 'cache_miss')!.total;
    await expect(count).toHaveText(String(misses));
    await more();
    await dashboardBounds.set({ strip: 'held' });
    const read = page.waitForRequest(isEvents);

    const heard = waitForSseEvent(page, { streamId: 'collection_changed', phase: 'message', event: 'collection_changed' });
    expect((await collection.walk()).announced).toBe(true);

    await heard;
    await read;
    await expect(dashboard.eventStrip).toHaveCount(1);
    await expect(dashboard.series).toHaveAttribute('aria-busy', 'false');
    await expect(count).toHaveText(String(misses));
    await dashboardBounds.set({});
    await expect(count).toHaveText(String(misses * 2));
    await expect(dashboard.optionsPanel).toBeVisible();
  });
});
