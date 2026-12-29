/**
 * The pointer over a series on the page (F164.3, F164.1): the crosshair stands at the point under it,
 * and its panel, beside it, has the figures the API gives of that point and its events, and says what a
 * click there does; a move renders nothing and asks nothing; and it says the new figures under a
 * pointer that stands still as the walk's event reads the series again. Where all of it stands besides,
 * over a series and over the rows, at the chart's end and at every UI size, is `src/hooks/use-chart-pointer.browser.test.tsx`'s, and the panel's words
 * `src/lib/dashboard/series-pointer.test.ts`'s and `rows-pointer.test.ts`'s. The figures are the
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
  const response = await page.request.get(`${backendUrl}/api/projects/ui/dashboard/series`, { params: { state } });
  expect(response.status(), await response.text()).toBe(200);
  return (await response.json()) as Series;
}

const box = async (locator: Locator) => (await locator.boundingBox())!;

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

const TALL = { width: 1280, height: 1100 };

test.describe('Over a series', () => {
  test('the crosshair stands at the point under the pointer, and the panel beside it has the point’s figures and its events, and what a click there does; a move renders and asks nothing', { tag: ['@core', '@wire'] }, async ({ page, backendUrl, people, projects, collection, shell, dashboard }) => {
    await setDesktopViewport(page, TALL);
    const { project, chip } = await load(people, projects, collection, 'weeks');
    const state = `t=all&by=project&p=time,day&m=r:overhead&m=cost.median.pturn&${chip}&col=source&dw=dots:all`;
    await shell.open(`${projectAddress(project)}${dashboardAddress(state)}`);
    await dashboard.settled();
    await expect(dashboard.seriesPanels).toHaveCount(2);
    const { points } = await answered(page, backendUrl, state);
    const surface = await box(dashboard.seriesSurface);
    const reads = viewReads(dashboard);
    const changes = await countChanges(page);
    await expect(dashboard.tip).toBeHidden();

    // In the place of the third day, off its middle, in the panel of the ratio; in whole pixels, as a mouse stands.
    const step = surface.width / points.length;
    const over = { x: Math.round(surface.x + 2.2 * step), y: Math.round(surface.y + 200) };
    await page.mouse.move(over.x, over.y, { steps: 3 });

    await expect(dashboard.cross).toHaveCount(1);
    const line = await box(dashboard.cross);
    expect(line.x + line.width / 2).toBeCloseTo(surface.x + 2.5 * step, 0);
    const tip = await box(dashboard.tip);
    expect([tip.x, tip.y].map(Math.round)).toEqual([over.x + 14, over.y + 14]);
    await expect(dashboard.tipHeads).toHaveText([/^(Mon|Tue|Wed|Thu|Fri|Sat|Sun) \d{1,2} [A-Z][a-z]{2}( \d{4})?$/, /^\d+ events?$/]);
    const share = figure('share', points[2].values[0]);
    expect((await dashboard.tipLines())[0]).toMatch(new RegExp(`^Overhead ratio: ${share} \\([\\d.]+×\\) · n ${points[2].n[0]}$`));
    expect((await dashboard.tipLines()).at(-1)).toBe('A click sets the time to it');
    expect(await changes()).toBe(0);
    expect(reads()).toEqual([]);
  });

  test('says the new figures under a pointer that stands still as the walk’s event reads the series again', { tag: '@live' }, async ({ page, people, projects, collection, shell, dashboard, deploymentSse }) => {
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
