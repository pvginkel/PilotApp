/**
 * The events under a series on a line (F164.6), a read of their own beside the series': on the real
 * answer, the strip marks the days that hold an error, the pointer counts a day's events by kind, and
 * Options has a switch per kind with its count, each change in place of the entry and asking nothing. The
 * read is asked once the series stands, which works while it is on its way, the page untinted however long
 * that is (F149), and is cancelled as the view goes elsewhere; one that fails leaves the strip out, says so
 * under the chart and in the banner, and comes by its Retry. It is of the points in view with nothing asked again but for another axis, a walk
 * reads it again in place, and it is kept as long as its tab (F160.6). How the strip, the pointer's lines
 * and the switches are drawn is the unit suite's, series-chart-events.browser.test.tsx and
 * event-options.browser.test.tsx beside the components. The figures are the weeks', six errors on five of
 * their twenty days, and the tally's, on projects of the spec's own.
 */

import type { Locator, Page, Request } from '@playwright/test';
import type { components } from '@/lib/api/generated/types';
import { apiPath } from '../support/api-routes';
import { test, expect } from '../support/fixtures';
import type { Collection } from '../support/collection';
import { NONE_LEFT } from '../support/dashboard-bounds';
import { expectConsoleError, makeUnique } from '../support/helpers';
import { getTestEventBuffer, waitForSseEvent } from '../support/helpers/test-events';
import { slowNetwork } from '../support/network';
import { dashboardAddress, type DashboardPage } from '../support/page-objects/dashboard-page';
import type { People } from '../support/people';
import { projectAddress, type Projects } from '../support/projects';
import { setDesktopViewport } from '../support/screen';

type Strip = components['schemas']['StripResponseSchema.7edbcdf'];

const EVENTS = '/api/projects/ui/dashboard/series/events';

const TALL = { width: 1500, height: 1100 };

/** The days of the weeks that hold work, and those that hold an error, by their places. */
const DAYS = 20;
const ERRORS = [3, 7, 9, 12, 19];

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
  const paths = [EVENTS, '/api/projects/ui/dashboard/series', '/api/projects/ui/dashboard/address'].map(apiPath);
  page.on('request', (request) => {
    const url = new URL(request.url());
    if (paths.includes(url.pathname)) reads.push([url.pathname, url.searchParams.get('state') ?? '']);
  });
  return () => reads;
}

const isEvents = (request: Request) => new URL(request.url()).pathname === EVENTS;

test.describe('The strip under a series', () => {
  test('marks the days that hold an error, and the pointer counts a day’s by kind as the API does; each kind has a switch in Options, with the API’s name and count, a change taking the entry in place and asking nothing, and a reload brings it back', { tag: ['@core', '@wire'] }, async ({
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

    // Over the strip, at the third week's Monday: two errors, and a wait beside them.
    const surface = await box(dashboard.seriesSurface);
    await page.mouse.move(Math.round(surface.x + (12.5 * surface.width) / DAYS), Math.round(surface.y + surface.height - 5));
    // A version was first seen that day too.
    await expect(dashboard.tipHeads).toHaveText([/^Mon /, /^\d+ events$/, 'A marker']);
    const lines = await dashboard.tipLines();
    const counted = lines.slice(1, lines.indexOf('A click sets the time to it'));
    const bucket = buckets.find(({ errors }) => errors === 2)!;
    expect(counted).toEqual(kinds.flatMap(({ label, is_error }, at) => (bucket.counts[at] === 0 ? [] : [is_error ? `${label}: ${bucket.counts[at]}` : `(${label}: ${bucket.counts[at]})`])));
    expect(counted.slice(0, 2).sort()).toEqual([expect.stringMatching(/: 1$/), expect.stringMatching(/: 1$/)]);
    expect(counted.length).toBeGreaterThan(2);
    expect(lines.at(-1)).toMatch(/^claude-code version 2\.1\.\d+, first seen .+ \(the one before it: 2\.1\.\d+\)$/);

    const named = (isError: boolean) => kinds.filter((kind) => kind.is_error === isError).map(({ label, total }) => `${label} ${total}`);
    const reads = dashboard.dashboardReads();
    const entries = await page.evaluate(() => history.length);
    await dashboard.options.click();
    expect(await dashboard.kindOptions('Error events')).toEqual(named(true));
    expect(await dashboard.kindOptions('Other events')).toEqual(named(false));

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

  test('is a read of its own, which the series never waits for: until it comes its room is kept, Options says it is on its way, the chart is read and zoomed, and the page is not tinted past the 8 s any other request may take', { tag: '@wire' }, async ({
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
    await expect.poll(() => [...new Set(reads().map(([path]) => path))]).toEqual(['/api/projects/ui/dashboard/address', '/api/projects/ui/dashboard/series', EVENTS]);
    expect(reads().at(-1)![1]).toBe(`t=all&by=project&p=time,day&${chip}`);
    await expect(dashboard.eventStrip).toHaveCount(0);
    const { height } = await box(dashboard.series);
    const { y } = await box(dashboard.seriesCaption);

    // Under way for longer than any other request may be, 8 s: no tint of a slow connection takes the presses. In two
    // moves, the stream's next heartbeat between them: one comes each 5 s, and a page that hears none for 10 s opens the
    // stream again and reads everything anew.
    await page.clock.fastForward('00:04');
    getTestEventBuffer(page).clear();
    await waitForSseEvent(page, { streamId: 'connection', phase: 'message', event: 'heartbeat' });
    await page.clock.fastForward('00:04');
    await expect(shell.connection).toHaveCount(0);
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

  test('still on its way as the view goes to other points is cancelled, before their series has come', { tag: '@cache' }, async ({ page, people, projects, collection, shell, dashboard, dashboardBounds }) => {
    const { project, chip } = await load(people, projects, collection, 'weeks');
    await dashboardBounds.set({ strip: 'held' });
    const underWay = page.waitForRequest(isEvents);
    await shell.open(`${projectAddress(project)}${dashboardAddress(`t=all&by=project&p=time,day&m=cost.sum&${chip}&col=none`)}`);
    await underWay;
    await expect(dashboard.quickFilter('Cache misses').count).toHaveText('17');
    const log: string[] = [];
    page.on('requestfailed', (request) => isEvents(request) && log.push(`the events: ${request.failure()?.errorText}`));
    page.on('requestfinished', (request) => new URL(request.url()).pathname === '/api/projects/ui/dashboard/series' && log.push('the series'));
    const restore = await slowNetwork(page, 1000);

    await dashboard.grain('Week').click();

    await expect.poll(() => log).toEqual(['the events: net::ERR_ABORTED', 'the series']);
    await restore();
    await dashboardBounds.set({});
    await expect.poll(() => placesOf(dashboard, dashboard.errorCells, 4)).toEqual([0, 1, 2, 3]);
  });

  test('that fails is left out, the chart drawn without it: a line under it and the banner say so, and Retry brings it', { tag: '@wire' }, async ({ page, people, projects, collection, shell, dashboard, dashboardBounds }) => {
    await setDesktopViewport(page, TALL);
    const { project, chip } = await load(people, projects, collection, 'weeks');
    await expectConsoleError(page, /409/);
    await dashboardBounds.set({ strip: 'refused' });

    await shell.open(`${projectAddress(project)}${dashboardAddress(`t=all&by=project&p=time,day&m=cost.sum&${chip}&col=none`)}`);

    await expect(dashboard.eventsFailed).toHaveText('The events did not load: the chart is drawn without them');
    await expect(dashboard.seriesPanels).toHaveCount(1);
    await expect(dashboard.bannerText).toContainText("ran past the engine's timeout");
    await expect(dashboard.eventStrip).toHaveCount(0);

    await dashboardBounds.set({});
    await dashboard.retry.click();

    await expect(dashboard.eventStrip).toHaveCount(1);
    expect(await placesOf(dashboard, dashboard.errorCells, DAYS)).toEqual(ERRORS);
    await expect(dashboard.eventsFailed).toHaveCount(0);
    await expect(dashboard.banner).toHaveCount(0);
  });
});

test.describe('The events of a series', () => {
  test('are of the points in view, Options’ counts too; no change of a figure, of the color, of the band or of the window asks for them again, another axis does, and a weekday’s asks for none', { tag: '@cache' }, async ({
    page,
    people,
    projects,
    collection,
    shell,
    dashboard,
  }) => {
    await setDesktopViewport(page, TALL);
    const { project, chip } = await load(people, projects, collection, 'weeks');
    await shell.open(`${projectAddress(project)}${dashboardAddress(`t=all&by=project&p=time,day&m=cost.sum&${chip}&col=none`)}`);
    await dashboard.settled();
    const reads = asked(page);
    const { x, y, width } = await box(dashboard.seriesSurface);
    const place = (at: number) => [Math.round(x + (at * width) / 10), Math.round(y + 120)] as const;
    await dashboard.windowTool('in').click();
    // The second and the third week.
    await expect(dashboard.inViewWords).toHaveText(/ · 10 of 20 days \(zoomed\)$/);
    // Two days on.
    await page.mouse.move(...place(8.5));
    await page.mouse.down({ button: 'right' });
    await page.mouse.move(...place(6.5), { steps: 4 });
    await page.mouse.up({ button: 'right' });
    await expect.poll(() => placesOf(dashboard, dashboard.errorCells, 10)).toEqual([0, 2, 5]);
    await dashboard.options.click();
    await expect(dashboard.option('event.api_error').getByTestId('dashboard.options.event.api_error.count')).toHaveText('1');
    await dashboard.bandReads.fill('5');
    await dashboard.bandReads.press('Enter');
    await dashboard.optionsClose.click();
    await expect.poll(() => reads().length).toBe(1);

    await dashboard.go(dashboardAddress(`t=all&by=project&p=time,day&m=calls.count&${chip}&col=source`));
    await expect(dashboard.legend).toBeVisible();
    await expect(dashboard.eventStrip).toHaveCount(1);
    const ofEvents = () => reads().filter(([path]) => path === EVENTS).length;
    expect(ofEvents()).toBe(0);

    // Another grain is another read, and so is an order.
    const read = page.waitForRequest(isEvents);
    await dashboard.grain('Week').click();
    await read;
    await expect.poll(() => placesOf(dashboard, dashboard.errorCells, 4)).toEqual([0, 1, 2, 3]);
    await dashboard.go(dashboardAddress(`t=all&by=pturn&p=order&m=cost.sum&${chip}&col=none`));
    await expect(dashboard.seriesCaption).toHaveText(/ →$/);
    await expect(dashboard.eventStrip).toHaveCount(1);
    // Each error in a turn of its own.
    expect(await placesOf(dashboard, dashboard.errorCells, 204)).toHaveLength(6);
    const before = ofEvents();

    await dashboard.go(dashboardAddress(`t=all&by=project&p=time,weekday&m=cost.sum&${chip}&col=none`));
    await expect(dashboard.seriesCaption).toHaveText('Weekday');
    await expect(dashboard.eventStrip).toHaveCount(0);
    await dashboard.settled();
    expect(ofEvents()).toBe(before);
  });

  test('are kept as long as their tab, past the five minutes a query no one reads is kept for: brought into view it draws them with every read refused', { tag: '@cache' }, async ({ page, people, projects, collection, shell, dashboard, dashboardBounds }) => {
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

  test('are read again in place on the walk’s event, the strip drawn until the new ones come', { tag: '@live' }, async ({ page, backendUrl, people, projects, collection, shell, dashboard, dashboardBounds, deploymentSse }) => {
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
