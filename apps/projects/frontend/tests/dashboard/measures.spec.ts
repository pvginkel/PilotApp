/**
 * The measures, the view's columns, with no chip (F163.4, F163.5, F161.6): a heading is the measure's
 * name, built on the page, which sorts by its column, largest first and then the other way, with the
 * arrow of the sort; dragged it moves its column, its × hides it, + Measure shows it again and its
 * panel changes it in place, each replacing the entry (F160.4). Within a tab a By's sort is kept
 * through a drill down and up, the link's the first it remembers; the tab keeps them in the browser
 * (F161.1), and Reset forgets them; the rest of what a tab remembers is
 * src/lib/dashboard/sorts.test.ts's. When a heading's controls show, what its panel holds, what the By
 * refuses and + Measure's list are the unit suite's, beside src/components/dashboard/measure-heads.tsx,
 * and the drag as it is drawn, in a table too, src/hooks/use-measure-heads.browser.test.tsx's. The
 * figures are the tally's, on two projects of the spec's own.
 */

import type { Locator, Page } from '@playwright/test';
import { test, expect } from '../support/fixtures';
import type { Collection } from '../support/collection';
import { makeUnique } from '../support/helpers';
import { dashboardAddress } from '../support/page-objects/dashboard-page';
import type { People } from '../support/people';
import { projectAddress, type Projects } from '../support/projects';

/** The tally loaded on two projects of the person's, and the chip that keeps them. */
async function tally(people: People, projects: Projects, collection: Collection) {
  const me = await people.signIn();
  const recipes = makeUnique('Recipes');
  const recipeBox = await projects.make({ name: recipes, members: [me.handle!] });
  const bikeLog = await projects.make({ name: makeUnique('Bikes'), members: [me.handle!] });
  await collection.loadScenario('tally', { 'recipe-box': recipeBox, 'bike-log': bikeLog });
  return { recipeBox, recipes, chip: `c=project:${[recipeBox, bikeLog].sort().join(',')}` };
}

const historyLength = (page: Page) => page.evaluate(() => history.length);

/** The state the address names, its tab's id read off. */
const stateOf = (page: Page) => decodeURIComponent(new URL(page.url()).hash.replace(/^#dash\/[^/=]+\//, ''));

/** The middle of what `locator` holds, in the page. */
async function middle(locator: Locator): Promise<{ x: number; y: number }> {
  const box = (await locator.boundingBox())!;
  return { x: box.x + box.width / 2, y: box.y + box.height / 2 };
}

/** A press on `heading`'s name lifted past 4 px and dragged over the middle of `over`'s left edge, the button held. */
async function dragOver(page: Page, heading: Locator, over: Locator): Promise<void> {
  const from = await middle(heading);
  const to = (await over.boundingBox())!;
  await page.mouse.move(from.x, from.y);
  await page.mouse.down();
  await page.mouse.move(from.x + 12, from.y + 6, { steps: 3 });
  await page.mouse.move(to.x + 2, to.y + to.height / 2, { steps: 5 });
}

test.describe('A measure’s heading', () => {
  test('is the measure’s name, built on the page, and sorts by its column, the largest first, then the other way, the entry in place', { tag: ['@core', '@wire'] }, async ({
    page,
    people,
    projects,
    collection,
    shell,
    dashboard,
  }) => {
    const { recipeBox, chip } = await tally(people, projects, collection);
    await shell.open(`${projectAddress(recipeBox)}${dashboardAddress(`t=all&by=project&m=cost.sum&m=cost.median.conversation&m=calls.count&${chip}&col=none`)}`);

    // The rows' answer labels the first two alike, "Cost".
    await expect(dashboard.measureHeadings).toHaveText(['Cost', 'Cost per conversation (median)', 'Calls']);
    await expect(dashboard.measure('Cost').arrow).toHaveText('▼');
    await expect(dashboard.labels.first()).toHaveText(/^Bikes/);
    const entries = await historyLength(page);

    await dashboard.measure('Calls').sort.click();

    await expect(dashboard.labels.first()).toHaveText(/^Recipes/);
    await expect(dashboard.measure('Calls').arrow).toHaveText('▼');
    await expect(dashboard.measure('Cost').arrow).toHaveCount(0);
    expect(stateOf(page)).toContain('o=desc,calls.count');

    await dashboard.measure('Calls').sort.click();

    await expect(dashboard.labels.first()).toHaveText(/^Bikes/);
    await expect(dashboard.measure('Calls').arrow).toHaveText('▲');
    expect(stateOf(page)).toContain('o=asc,calls.count');

    // Dragged before the first, its column moves there, and the rows keep their sort.
    await dragOver(page, dashboard.measure('Calls').sort, dashboard.measure('Cost').head);
    await expect(dashboard.dragGhost).toHaveText('Calls');
    await expect(dashboard.dropMark).toBeVisible();
    await page.mouse.up();
    await expect(dashboard.measureHeadings).toHaveText(['Calls', 'Cost', 'Cost per conversation (median)']);
    await expect(dashboard.labels.first()).toHaveText(/^Bikes/);
    expect(stateOf(page)).toContain('m=calls.count&m=cost.sum&m=cost.median.conversation');
    expect(stateOf(page)).toContain('o=asc,calls.count');

    // Its × hides it, its sort forgotten, and + Measure shows it again.
    await dashboard.measure('Calls').head.hover();
    await dashboard.measure('Calls').remove.click();
    await expect(dashboard.measureHeadings).toHaveText(['Cost', 'Cost per conversation (median)']);
    await dashboard.addMeasure.click();
    await dashboard.addMeasureEntry('Calls').click();
    await expect(dashboard.measureHeadings).toHaveText(['Cost', 'Cost per conversation (median)', 'Calls']);
    expect(stateOf(page)).not.toContain('o=');

    // Its panel changes it in place, open as the view is read again.
    await dashboard.measure('Cost').head.hover();
    await dashboard.measure('Cost').menu.click();
    await dashboard.paneChoice('aggregate', 'median').click();
    await expect(dashboard.measureHeadings).toHaveText(['Cost (median)', 'Cost per conversation (median)', 'Calls']);
    await expect(dashboard.measurePaneName).toHaveText('Cost (median)');
    expect(await historyLength(page)).toBe(entries);
  });
});

test.describe('A By’s sort within a tab', () => {
  test('is kept through a drill down and up, the link’s the first it remembers, in the browser too; Reset forgets the others', { tag: '@persist' }, async ({
    page,
    people,
    projects,
    collection,
    shell,
    dashboard,
  }) => {
    const { recipeBox, recipes, chip } = await tally(people, projects, collection);
    await shell.open(`${projectAddress(recipeBox)}${dashboardAddress(`t=all&by=project&m=cost.sum&m=calls.count&${chip}&col=none&o=asc,calls.count`)}`);
    await expect(dashboard.labels.first()).toHaveText(/^Bikes/);

    await dashboard.row(recipes).click();
    await expect(dashboard.labels).toHaveText(['Sort the spices', '(No Errand)']);
    expect(stateOf(page)).not.toContain('o=');
    await dashboard.measure('Cost').sort.click();
    await expect(dashboard.labels).toHaveText(['(No Errand)', 'Sort the spices']);
    expect(stateOf(page)).toContain('o=asc,cost.sum');

    await dashboard.pathSegments.first().click();

    await expect(dashboard.labels.first()).toHaveText(/^Bikes/);
    expect(stateOf(page)).toContain('by=project&');
    expect(stateOf(page)).toContain('o=asc,calls.count');
    expect(await dashboard.keptSorts()).toEqual({ errand: { direction: 'asc', column: 'cost.sum' } });

    // A new build's reload: the tab's sorts come back from the browser.
    await page.reload();
    await dashboard.row(recipes).click();
    await expect(dashboard.labels).toHaveText(['(No Errand)', 'Sort the spices']);
    expect(stateOf(page)).toContain('o=asc,cost.sum');

    await dashboard.reset.click();
    await expect(dashboard.labels.first()).toHaveText(/^Bikes/);
    expect(stateOf(page)).toContain('o=asc,calls.count');
    await dashboard.row(recipes).click();
    await expect(dashboard.labels).toHaveText(['Sort the spices', '(No Errand)']);
    expect(stateOf(page)).not.toContain('o=');
  });
});
