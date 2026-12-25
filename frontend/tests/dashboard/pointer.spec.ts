/**
 * The pointer over a chart (F164.3, F164.1). Over a series the crosshair stands at its point across
 * every panel, the dot under it grows, and its panel has each measure's figure there and the item it
 * is on; over the rows every measure's figure of the row, the color's split and the same place on
 * every column's scale. The panel stands left of the pointer where its right has no room. All of it is
 * drawn by hand: a move renders nothing and asks nothing. It stands where the pointer is at every UI
 * size, and says what lies under a pointer that stands still as the page scrolls or the walk's event
 * reads the figures again. The rules' own spec is `pointer-rules.spec.ts`. The figures are the
 * tally's (`TALLY`) and the weeks', on two projects of the spec's own.
 */

import type { Locator, Page } from '@playwright/test';
import type { components } from '@/lib/api/generated/types';
import { figure } from '@/lib/dashboard/figures';
import { test, expect } from '../support/fixtures';
import { TALLY, type Collection } from '../support/collection';
import { makeUnique } from '../support/helpers';
import { waitForSseEvent } from '../support/helpers/test-events';
import { dashboardAddress, type DashboardPage } from '../support/page-objects/dashboard-page';
import type { People } from '../support/people';
import { projectAddress, type Projects } from '../support/projects';
import { setDesktopViewport } from '../support/screen';

type Series = components['schemas']['SeriesResponseSchema.7edbcdf'];

/** The scenario loaded on two projects of the person's, and the chip that keeps them; `more` loads the tally on two more, under the chip `four` that keeps them all. */
async function load(people: People, projects: Projects, collection: Collection, scenario: 'tally' | 'weeks') {
  const me = await people.signIn();
  const ids: string[] = [];
  for (const name of ['Recipes', 'Bikes', 'Pantry', 'Rides']) ids.push(await projects.make({ name: makeUnique(name), members: [me.handle!] }));
  await collection.loadScenario(scenario, { 'recipe-box': ids[0], 'bike-log': ids[1] });
  const chipOf = (kept: string[]) => `c=project:${[...kept].sort().join(',')}`;
  return { project: ids[0], chip: chipOf(ids.slice(0, 2)), four: chipOf(ids), more: () => collection.loadScenario('tally', { 'recipe-box': ids[2], 'bike-log': ids[3] }) };
}

async function answered(page: Page, backendUrl: string, state: string): Promise<Series> {
  const response = await page.request.get(`${backendUrl}/api/dashboard/series`, { params: { state } });
  expect(response.status(), await response.text()).toBe(200);
  return (await response.json()) as Series;
}

const box = async (locator: Locator) => (await locator.boundingBox())!;

/** The middle of a line, or of a dot, across the window. */
async function middle(locator: Locator): Promise<number> {
  const { x, width } = await box(locator);
  return x + width / 2;
}

/** Counts from the call on what the page changes of the view's card but what follows the pointer; read by the answer. */
async function countChanges(page: Page): Promise<() => Promise<number>> {
  await page.evaluate(() => {
    const seen = { changes: 0 };
    Object.assign(window, { seen });
    const follows = '[data-testid="dashboard.tip"], [data-testid="dashboard.cross"]';
    new MutationObserver((records) => {
      seen.changes += records.filter(({ target }) => !(target instanceof Element && target.closest(follows) !== null)).length;
    }).observe(document.querySelector('[data-testid="dashboard.card"]')!, { subtree: true, childList: true, attributes: true, characterData: true });
  });
  return () => page.evaluate(() => (window as unknown as { seen: { changes: number } }).seen.changes);
}

/** The states the page asks the view's address and its figures of from the call on; read by the answer. */
function viewReads(dashboard: DashboardPage): () => string[] {
  const reads = [dashboard.addressReads(), dashboard.rowsReads(), dashboard.seriesReads()];
  return () => reads.flatMap((each) => each());
}

/** The pointer moved to `x` and `y`, in whole pixels, as a mouse stands; where it stands. */
async function point(page: Page, x: number, y: number) {
  const spot = { x: Math.round(x), y: Math.round(y) };
  await page.mouse.move(spot.x, spot.y, { steps: 3 });
  return spot;
}

/** How far the pointer's panel stands beside the pointer at `x`. */
async function beside(panel: Locator, x: number): Promise<number> {
  const { x: left, width } = await box(panel);
  return left > x ? left - x : x - (left + width);
}

/** Each step of the UI's size, 97 to 110 %. */
const zoomOf = (step: number) => (29 + step) / 30;

const TALL = { width: 1280, height: 1100 };

test.describe('Over a series', () => {
  test('the crosshair stands at the point under the pointer, its dot grown, the panel with every measure’s figure there and the item it is on, left of the pointer where its right has no room; a move renders and asks nothing', {
    tag: '@core',
  }, async ({ page, backendUrl, people, projects, collection, shell, dashboard }) => {
    await setDesktopViewport(page, TALL);
    const { project, chip } = await load(people, projects, collection, 'weeks');
    const state = `t=all&by=project&p=time,day&m=r:overhead&m=cost.median.pturn&${chip}&col=source&dw=dots:all`;
    await shell.open(`${projectAddress(project)}${dashboardAddress(state)}`);
    await dashboard.settled();
    await expect(dashboard.seriesPanels).toHaveCount(2);
    const { points, measures } = await answered(page, backendUrl, state);
    const surface = await box(dashboard.seriesSurface);
    const step = surface.width / points.length;
    const reads = viewReads(dashboard);
    const changes = await countChanges(page);
    await expect(dashboard.tip).toBeHidden();
    await expect(dashboard.cross).toHaveCount(0);

    // In the place of the third day, off its middle, in the panel of the ratio.
    const over = await point(page, surface.x + 2.2 * step, surface.y + 200);

    await expect(dashboard.cross).toHaveCount(1);
    expect(await middle(dashboard.cross)).toBeCloseTo(surface.x + 2.5 * step, 0);
    const line = await box(dashboard.cross);
    expect(Math.abs(line.y - surface.y) + Math.abs(line.y + line.height - surface.y - surface.height)).toBeLessThan(2);
    expect(await middle(dashboard.hotDot)).toBeCloseTo(surface.x + 2.5 * step, 0);
    // The dot a point has is 4 px and less of radius; grown, near twice that.
    expect((await box(dashboard.hotDot)).width).toBeGreaterThan(14);
    await expect(dashboard.tipHeads).toHaveText([/^(Mon|Tue|Wed|Thu|Fri|Sat|Sun) \d{1,2} [A-Z][a-z]{2}( \d{4})?$/, /^\d+ events?$/]);
    const share = figure('share', points[2].values[0]);
    expect((await dashboard.tipLines())[0]).toMatch(new RegExp(`^Overhead ratio: ${share} \\([\\d.]+×\\) · n ${points[2].n[0]}$`));
    expect((await dashboard.tipLines()).at(-1)).toBe('A click sets the time to it');
    const tip = await box(dashboard.tip);
    expect([tip.x, tip.y].map(Math.round)).toEqual([over.x + 14, over.y + 14]);

    // The last day's dearest turn, an item's dot in the second panel.
    const last = points.length - 1;
    const dots = measures[1].dots!;
    const dearest = dots.reduce((found, dot, at) => (dot.point === last && (found < 0 || dot.value > dots[found].value) ? at : found), -1);
    const within = dots.filter((dot) => dot.point === last);
    const x = surface.x + (last + 0.12 + (0.76 * (within.indexOf(dots[dearest]) + 0.5)) / within.length) * step;
    const [zero, , top] = await Promise.all([0, 1, 2].map((index) => dashboard.seriesPanel(1).scale.nth(index).boundingBox()));
    const largest = Math.max(...dots.map(({ value }) => value));
    const y = zero!.y + zero!.height / 2 - ((zero!.y - top!.y) * dots[dearest].value) / largest;
    const on = await point(page, x, y);

    await expect(dashboard.tipHeads.last()).toHaveText(new RegExp(`^${dots[dearest].label} — \\d{1,2} [A-Z][a-z]{2} \\d\\d:\\d\\d$`));
    expect(await dashboard.tipLines()).toContainEqual(expect.stringMatching(/^> Cost: \$/));
    expect((await dashboard.tipLines()).at(-1)).toBe('A click opens this item');
    expect(await middle(dashboard.hotDot)).toBeCloseTo(x, 0);
    // At the chart's right end the panel stands left of the pointer.
    const left = await box(dashboard.tip);
    expect(left.x + left.width).toBeCloseTo(on.x - 14, 0);

    await page.mouse.move(surface.x + 200, surface.y - 40);
    await expect(dashboard.tip).toBeHidden();
    await expect(dashboard.cross).toHaveCount(0);
    await expect(dashboard.hotDot).toHaveCount(0);
    expect(await changes()).toBe(0);
    expect(reads()).toEqual([]);
  });

  for (const size of [0, 4]) {
    test(`stands where the pointer is at the UI size ${Math.round(zoomOf(size) * 100)} %`, async ({ page, people, projects, collection, shell, dashboard }) => {
      const { project, chip } = await load(people, projects, collection, 'tally');
      await page.addInitScript((step) => localStorage.setItem('pilot', JSON.stringify({ size: step })), size);
      await shell.open(`${projectAddress(project)}${dashboardAddress(`t=all&by=pturn&p=order&m=cost.sum&m=cost.median&${chip}&col=none`)}`);
      await dashboard.settled();
      await expect(dashboard.seriesPanels).toHaveCount(2);
      const surface = await box(dashboard.seriesSurface);
      const step = surface.width / TALLY.turns;
      // At either end of the fourth turn's place, where a measure left zoomed reads the turn beside it.
      for (const inside of [3.03, 3.97]) {
        const at = await point(page, surface.x + inside * step, surface.y + 100);
        expect(await middle(dashboard.cross)).toBeCloseTo(surface.x + 3.5 * step, 0);
        expect(await beside(dashboard.tip, at.x)).toBeCloseTo(14 * zoomOf(size), 0);
        expect((await box(dashboard.tip)).y - at.y).toBeCloseTo(14 * zoomOf(size), 0);
      }
    });
  }

  test('says the new figures under a pointer that stands still as the walk’s event reads the series again', async ({ page, people, projects, collection, shell, dashboard, deploymentSse }) => {
    const { project, four, more } = await load(people, projects, collection, 'tally');
    await shell.open(`${projectAddress(project)}${dashboardAddress(`t=all&by=project&p=time,qweek&m=calls.count&${four}&col=none`)}`);
    await dashboard.settled();
    await deploymentSse.ensureConnected();
    await expect(dashboard.seriesPanels).toHaveCount(1);
    const surface = await box(dashboard.seriesSurface);
    await page.mouse.move(surface.x + surface.width - 40, surface.y + 100);
    const calls = async () => (await dashboard.tipLines())[0];
    expect(await calls()).toBe(`Calls: ${TALLY.calls} (1.0×) · n ${TALLY.calls}`);

    await more();
    const heard = waitForSseEvent(page, { streamId: 'collection_changed', phase: 'message', event: 'collection_changed' });
    expect((await collection.walk()).announced).toBe(true);
    await heard;

    await expect.poll(calls).toBe(`Calls: ${2 * TALLY.calls} (1.0×) · n ${2 * TALLY.calls}`);
    await expect(dashboard.cross).toHaveCount(1);
  });
});

test.describe('Over the rows', () => {
  test('the panel has every measure’s figure of the row, the one under the pointer apart, and the color’s split; the crosshair the same place on every column’s scale, with the amount there; over a label the whole name, over the All row its figures', async ({ page, people, projects, collection, shell, dashboard }) => {
    const { project, chip } = await load(people, projects, collection, 'tally');
    await shell.open(`${projectAddress(project)}${dashboardAddress(`t=all&by=project&m=cost.sum&m=calls.count&${chip}&col=psession`)}`);
    await dashboard.settled();
    const recipes = dashboard.rows.filter({ has: dashboard.labels.getByText(/^Recipes/) });
    const name = (await recipes.getByTestId('dashboard.row.label').textContent())!;
    const reads = viewReads(dashboard);
    const changes = await countChanges(page);
    const bar = await box(recipes.locator('rect.bseg').first());
    const rows = await box(dashboard.rowsChart);

    const over = await point(page, bar.x + bar.width / 2, bar.y + 5);

    await expect(dashboard.tipHeads).toHaveText([name, 'Cost, by Pilot session']);
    expect(await dashboard.tipLines()).toEqual([
      '> Cost: $1.11 · n 13',
      'Calls: 13 · n 13',
      '#2 Sort the spices: $0.86 · 78%',
      'Project chat: $0.25 · 22%',
    ]);
    await expect(dashboard.cross).toHaveCount(2);
    expect(await middle(dashboard.cross.first())).toBeCloseTo(over.x, 0);
    // As far into the second column's bars as into the first's.
    const [cost, calls] = await dashboard.rowsChart.locator('line.grid').evaluateAll((lines) => lines.slice(0, 2).map((line) => line.getBoundingClientRect().x + 8));
    expect((await middle(dashboard.cross.last())) - calls).toBeCloseTo(over.x - cost, 0);
    await expect(dashboard.crossWords).toHaveText([/^\$\d\.\d\d$/, /^\d+$/]);

    await recipes.getByTestId('dashboard.row.label').hover();
    await expect(dashboard.tipHeads).toHaveText([`Project · ${name}`]);
    expect(await dashboard.tipLines()).toEqual([]);
    await expect(dashboard.cross).toHaveCount(0);

    await dashboard.allValues.first().hover();
    await expect(dashboard.tipHeads).toHaveText(['All — All time']);
    expect(await dashboard.tipLines()).toEqual([`> Cost: $2.29 · n ${TALLY.calls}`, `Calls: ${TALLY.calls} · n ${TALLY.calls}`]);

    await page.mouse.move(rows.x + 200, rows.y + rows.height + 200);
    await expect(dashboard.tip).toBeHidden();
    expect(await changes()).toBe(0);
    expect(reads()).toEqual([]);
  });

  test('the crosshair stands at the pointer at a larger UI size', async ({ page, people, projects, collection, shell, dashboard }) => {
    const { project, chip } = await load(people, projects, collection, 'tally');
    await page.addInitScript(() => localStorage.setItem('pilot', JSON.stringify({ size: 4 })));
    await shell.open(`${projectAddress(project)}${dashboardAddress(`t=all&by=project&m=cost.sum&m=calls.count&${chip}&col=none`)}`);
    await dashboard.settled();
    await expect(dashboard.rows).toHaveCount(2);
    const bar = await box(dashboard.rows.first().locator('rect.bseg').last());

    const over = await point(page, bar.x + bar.width - 3, bar.y + 5);

    expect(await middle(dashboard.cross.last())).toBeCloseTo(over.x, 0);
    expect(await beside(dashboard.tip, over.x)).toBeCloseTo(14 * zoomOf(4), 0);
  });

  test('says the row under a pointer that stands still as the rows scroll under it, and goes with a drag', async ({ page, people, projects, collection, shell, dashboard }) => {
    const { project, chip } = await load(people, projects, collection, 'weeks');
    await shell.open(`${projectAddress(project)}${dashboardAddress(`t=all&by=pturn&m=cost.sum&${chip}&col=none`)}`);
    await dashboard.settled();
    await expect(dashboard.rows).toHaveCount(40);
    const third = await box(dashboard.rows.nth(2));
    await page.mouse.move(third.x + third.width / 2, third.y + third.height / 2);
    const head = (index: number) => dashboard.rows.nth(index).evaluate((row) => Array.from(row.querySelectorAll('[data-testid="dashboard.row.label"], [data-testid="dashboard.row.at"]'), (text) => text.textContent).join(' — '));
    await expect(dashboard.tipHeads).toHaveText([await head(2)]);

    // Five rows on, the pointer standing.
    const height = (await box(dashboard.rows.nth(3))).y - third.y;
    await dashboard.main.evaluate((main, by) => (main.scrollTop += by), 5 * height);

    await expect(dashboard.tipHeads).toHaveText([await head(7)]);

    await page.mouse.down();
    await page.mouse.move(third.x + third.width / 2, third.y + third.height / 2 + 3);
    await expect(dashboard.tip).toBeHidden();
    await expect(dashboard.cross).toHaveCount(0);
  });
});
