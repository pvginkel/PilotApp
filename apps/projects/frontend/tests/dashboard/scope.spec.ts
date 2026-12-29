/**
 * The view's scope above its card (F162.3, F162.4): a row of the view drills into its value, a
 * project's into its widest kind of work, and into its Pilot sessions where it holds none in the
 * view's time; the drill path one segmented bar, All first, then a segment per level, its kind small
 * and muted before its value's words; a parent's press goes back to it with its By, All's clears the
 * drill, each a new entry (F160.4); a tab is named by its drill's last level (F161.2). What a row of
 * each By drills into is src/lib/dashboard/scope.test.ts's, what a project's opens in which time
 * backend/tests/dashboard/test_tally.py's, and a Call's row, whose conversation is read in the drawer,
 * `reader.spec.ts`'s. A level opened cold is named by a lookup, and a sitting by
 * the moment it began. A dimension's pane, from the filter picker, lists its values in scope, searched,
 * and adds a chip of those picked; how the chips, the picker and the pane are drawn and what a press on
 * each does is src/components/dashboard/scope.browser.test.tsx's. The figures are the tally's, on two
 * projects of the spec's own.
 */

import type { Page } from '@playwright/test';
import { test, expect } from '../support/fixtures';
import type { Collection } from '../support/collection';
import { NONE_LEFT } from '../support/dashboard-bounds';
import { dayTime } from '@/lib/dashboard/dates';
import { expectConsoleError, makeUnique } from '../support/helpers';
import { dashboardAddress } from '../support/page-objects/dashboard-page';
import type { People } from '../support/people';
import { projectAddress, type Projects } from '../support/projects';

/** The tally loaded on two projects of the person's: their ids and names, and the chip that keeps them. */
async function tally(people: People, projects: Projects, collection: Collection) {
  const me = await people.signIn();
  const recipes = makeUnique('Recipes');
  const bikes = makeUnique('Bikes');
  const recipeBox = await projects.make({ name: recipes, members: [me.handle!] });
  const bikeLog = await projects.make({ name: bikes, members: [me.handle!] });
  await collection.loadScenario('tally', { 'recipe-box': recipeBox, 'bike-log': bikeLog });
  return { recipeBox, recipes, bikes, chip: `c=project:${[recipeBox, bikeLog].sort().join(',')}` };
}

/** The keys of the rows of `by` the tally answers under `chip`, by their labels, in the answer's order. */
async function keysOf(page: Page, backendUrl: string, by: string, chip: string): Promise<{ key: string; label: string }[]> {
  const response = await page.request.get(`${backendUrl}/api/projects/ui/dashboard/rows`, { params: { state: `t=all&by=${by}&m=cost.sum&${chip}` } });
  expect(response.status(), await response.text()).toBe(200);
  return ((await response.json()) as { rows: { key: string; label: string }[] }).rows.map(({ key, label }) => ({ key, label }));
}

/** The time between the two turns of the tally's work item on the recipe box, in which that project has its chat alone, as a state writes it. */
async function betweenTheTurns(page: Page, backendUrl: string, chip: string): Promise<string> {
  const response = await page.request.get(`${backendUrl}/api/projects/ui/dashboard/rows`, { params: { state: `t=all&by=pturn&m=calls.count&${chip}` } });
  expect(response.status(), await response.text()).toBe(200);
  const { rows, zone } = (await response.json()) as { rows: { label: string; at: string }[]; zone: string };
  const started = (label: string) => new Date(rows.find((row) => row.label === label)!.at);
  // A bound reads YYYY-MM-DDTHH:MM:SS in the engine's zone, as Swedish writes a date and a time.
  const bound = (at: Date) => at.toLocaleString('sv-SE', { timeZone: zone }).replace(' ', 'T').replaceAll(':', '%3A');
  return `t=c,${bound(started('Turn 1 · person'))},${bound(started('Turn 2 · continuation'))}`;
}

const historyLength = (page: Page) => page.evaluate(() => history.length);

/** The state the address names, its tab's id read off. */
const stateOf = (page: Page) => decodeURIComponent(new URL(page.url()).hash.replace(/^#dash\/[^/=]+\//, ''));

test.describe('The drill path', () => {
  test('a row drills into its value, the path naming each level and the tab the last; a parent’s press goes back to it with its By, All’s clears the drill, each a new entry', { tag: ['@core', '@flow'] }, async ({
    page,
    people,
    projects,
    collection,
    shell,
    dashboard,
  }) => {
    const { recipeBox, recipes, bikes, chip } = await tally(people, projects, collection);
    await shell.open(`${projectAddress(recipeBox)}${dashboardAddress(`t=all&by=project&m=cost.sum&${chip}`)}`);
    await expect(dashboard.labels).toHaveText([bikes, recipes]);
    await expect(dashboard.pathSegments).toHaveText(['All']);
    await expect(dashboard.pathSegments).toHaveAttribute('aria-current', 'location');
    await expect(dashboard.tab).toHaveText('Project');
    const entries = await historyLength(page);

    await dashboard.row(recipes).click();

    await expect(dashboard.labels).toHaveText(['Sort the spices', '(No Errand)']);
    expect(stateOf(page)).toContain(`by=errand&m=cost.sum&dr=project:${recipeBox}@project&`);
    await expect(dashboard.pathKinds).toHaveText(['Project']);
    await expect(dashboard.pathValues).toHaveText([recipes]);
    await expect(dashboard.tab).toHaveText(recipes);
    expect(await historyLength(page)).toBe(entries + 1);
    const kind = dashboard.pathKinds.first();
    expect(Number.parseFloat(await kind.evaluate((element) => getComputedStyle(element).fontSize))).toBeLessThan(
      Number.parseFloat(await dashboard.pathValues.first().evaluate((element) => getComputedStyle(element).fontSize)),
    );

    await dashboard.row('Sort the spices').click();

    await expect(dashboard.pathKinds).toHaveText(['Project', 'Errand']);
    await expect(dashboard.pathValues).toHaveText([recipes, 'Sort the spices']);
    await expect(dashboard.allValues).toHaveText(['$0.86']);
    expect(stateOf(page)).toMatch(/^t=all&by=conversation&.*&dr=errand:[^&]+@errand&/);
    await expect(dashboard.path).toHaveAttribute('title', `All › Project ${recipes} › Errand Sort the spices`);
    await expect(dashboard.tab).toHaveText('Sort the spices');

    await dashboard.pathSegments.nth(1).click();

    await expect(dashboard.labels).toHaveText(['Sort the spices', '(No Errand)']);
    expect(stateOf(page)).toContain(`by=errand&m=cost.sum&dr=project:${recipeBox}@project&`);
    expect(stateOf(page)).not.toContain('dr=errand');
    await expect(dashboard.pathValues).toHaveText([recipes]);

    await dashboard.pathSegments.first().click();

    await expect(dashboard.labels).toHaveText([bikes, recipes]);
    expect(stateOf(page)).not.toContain('dr=');
    expect(stateOf(page)).toContain('by=project&');
    await expect(dashboard.pathSegments).toHaveText(['All']);
    await expect(dashboard.tab).toHaveText('Project');
    expect(await historyLength(page)).toBe(entries + 4);

    await page.goBack();
    await expect(dashboard.pathValues).toHaveText([recipes]);
    await expect(dashboard.labels).toHaveText(['Sort the spices', '(No Errand)']);
  });

  test('a row of the last answer drills into nothing while the answer for the time shown has not come', { tag: '@cache' }, async ({
    page,
    backendUrl,
    people,
    projects,
    collection,
    shell,
    dashboard,
    dashboardBounds,
  }) => {
    const { recipeBox, recipes, bikes, chip } = await tally(people, projects, collection);
    const between = await betweenTheTurns(page, backendUrl, chip);
    await shell.open(`${projectAddress(recipeBox)}${dashboardAddress(`t=all&by=project&m=cost.sum&${chip}`)}`);
    await expect(dashboard.row(recipes)).toHaveAttribute('role', 'button');

    // The read of the other time refused, the rows over all time stay drawn, where the recipe box opens its errand.
    await expectConsoleError(page, /409/);
    await dashboardBounds.set({ timeout_seconds: NONE_LEFT });
    await dashboard.go(dashboardAddress(`${between}&by=project&m=cost.sum&${chip}`));
    await expect(dashboard.banner).toBeVisible();
    await expect(dashboard.labels).toHaveText([bikes, recipes]);
    await expect(dashboard.row(recipes)).not.toHaveAttribute('role', 'button');

    await dashboardBounds.set({});
    await dashboard.retry.click();
    await expect(dashboard.row(recipes)).toHaveAttribute('role', 'button');
    await dashboard.row(recipes).click();
    await expect(dashboard.labels).toHaveText(['Project chat']);
  });

  test('a level opened cold is named by a lookup, in the path and on the tab', { tag: '@wire' }, async ({ page, backendUrl, people, projects, collection, shell, dashboard }) => {
    const { recipeBox, recipes, chip } = await tally(people, projects, collection);
    const session = (await keysOf(page, backendUrl, 'psession', chip)).find((row) => row.label === '#2 Sort the spices')!.key;
    await shell.open(`${projectAddress(recipeBox)}${dashboardAddress(`t=all&by=pturn&m=cost.sum&dr=project:${recipeBox}@project&dr=psession:${session}@psession&${chip}`)}`);

    await expect(dashboard.labels).toHaveText(['Turn 1 · brief', 'Turn 2 · continuation']);
    await expect(dashboard.pathValues).toHaveText([recipes, '#2 Sort the spices']);
    await expect(dashboard.tab).toHaveText('#2 Sort the spices');
  });

  test('a sitting is named by the moment it began, in words: its row, the drawer on it, the drill path and the tab', { tag: '@wire' }, async ({ page, backendUrl, people, projects, collection, shell, dashboard }) => {
    const { recipeBox } = await tally(people, projects, collection);
    const response = await page.request.get(`${backendUrl}/api/projects/ui/dashboard/rows`, { params: { state: 't=all&by=sitting&m=cost.sum' } });
    expect(response.status(), await response.text()).toBe(200);
    const { rows, zone } = (await response.json()) as { rows: { key: string | null }[]; zone: string };
    // The dearest of them that has one, among the first drawn.
    const key = rows.find((row) => row.key !== null)!.key!;
    const began = dayTime(key, zone);
    const row = dashboard.rows.and(page.locator(`[data-key="${key}"]`));
    await shell.open(`${projectAddress(recipeBox)}${dashboardAddress('t=all&by=sitting&m=cost.sum&col=none')}`);

    await expect(row.getByTestId('dashboard.row.label')).toHaveText(began);
    await row.hover();
    await dashboard.rowItems(row).click();
    await expect(dashboard.drawerTitle).toHaveText(`Items of Sitting ${began}`);
    await row.click();
    await expect(dashboard.pathValues).toHaveText([began]);
    await expect(dashboard.tab).toHaveText(began);
  });
});

test.describe('A filter’s chip', () => {
  test('a dimension’s pane lists its values in scope, searched, and adds a chip of those picked', { tag: '@wire' }, async ({ page, people, projects, collection, shell, dashboard }) => {
    const { recipeBox, recipes, chip } = await tally(people, projects, collection);
    await shell.open(`${projectAddress(recipeBox)}${dashboardAddress(`t=all&by=project&m=cost.sum&${chip}`)}`);
    await expect(dashboard.rows).toHaveCount(2);
    const entries = await historyLength(page);

    await dashboard.addFilter.click();
    await dashboard.filterGroup('Parts').getByText('Pilot session', { exact: true }).click();

    await expect(dashboard.paneLabels).toHaveText(['#2 Tidy the ride notes', '#2 Sort the spices', 'Project chat']);
    await expect(dashboard.paneAmounts).toHaveText(['$1.18 · 3', '$0.86 · 10', '$0.25 · 3']);
    await dashboard.paneSearch.fill('spices');
    await expect(dashboard.paneSearch).toHaveValue('spices');
    await expect(dashboard.paneLabels).toHaveText(['#2 Sort the spices']);
    await dashboard.paneValue('#2 Sort the spices').getByRole('checkbox').check();
    await dashboard.paneApply.click();

    await expect(dashboard.labels).toHaveText([recipes]);
    await expect(dashboard.allValues).toHaveText(['$0.86']);
    expect(stateOf(page)).toMatch(/&c=psession:[^&]+&/);
    await expect(dashboard.chipWords(dashboard.chips.last())).toHaveText('Pilot session: #2 Sort the spices');
    expect(await historyLength(page)).toBe(entries + 1);
  });
});

