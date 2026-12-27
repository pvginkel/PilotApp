/**
 * A filter on a measure, made from its column (F162.5): Filter… in a heading's panel opens the
 * threshold's pane in the panel's place; a threshold joins the scope's chips, a new entry, and its
 * chip's words open the pane to change it or remove it. On the By's rows it keeps or marks the rows
 * that pass, a ratio's among them. What the pane holds, on the By's rows and on each item, is
 * src/components/dashboard/threshold-pane.browser.test.tsx's, what a threshold on each item keeps
 * backend/tests/dashboard/rows/test_rows_threshold.py's, and the quick filter made of one
 * `quick-filters.spec.ts`'s. The figures are the tally's (`TALLY`), on two projects of the spec's
 * own: cost per call $0.39 on Bikes and $0.09 on Recipes.
 */

import type { Page } from '@playwright/test';
import { test, expect } from '../support/fixtures';
import type { Collection } from '../support/collection';
import { makeUnique } from '../support/helpers';
import { dashboardAddress, type DashboardPage } from '../support/page-objects/dashboard-page';
import type { People } from '../support/people';
import { projectAddress, type Projects } from '../support/projects';

/** The tally loaded on two projects of the person's, and the chip that keeps them. */
async function tally(people: People, projects: Projects, collection: Collection) {
  const me = await people.signIn();
  const recipeBox = await projects.make({ name: makeUnique('Recipes'), members: [me.handle!] });
  const bikeLog = await projects.make({ name: makeUnique('Bikes'), members: [me.handle!] });
  await collection.loadScenario('tally', { 'recipe-box': recipeBox, 'bike-log': bikeLog });
  return { recipeBox, chip: `c=project:${[recipeBox, bikeLog].sort().join(',')}` };
}

const historyLength = (page: Page) => page.evaluate(() => history.length);

/** The heading's panel of the measure named `name` opened, by its menu's sign, which shows under the pointer. */
async function openPanel(dashboard: DashboardPage, name: string): Promise<void> {
  await dashboard.measure(name).head.hover();
  await dashboard.measure(name).menu.click();
}

/** The state the address names, its tab's id read off. */
const stateOf = (page: Page) => decodeURIComponent(new URL(page.url()).hash.replace(/^#dash\/[^/=]+\//, ''));

test.describe('A filter on a measure', () => {
  test('on a ratio, by Filter… in its heading’s panel, joins the chips, a new entry, the By’s rows that pass kept; its words open it to change it, to mark and to remove it', { tag: ['@core', '@wire'] }, async ({
    page,
    people,
    projects,
    collection,
    shell,
    dashboard,
  }) => {
    const { recipeBox, chip } = await tally(people, projects, collection);
    await shell.open(`${projectAddress(recipeBox)}${dashboardAddress(`t=all&by=project&m=cost.sum&m=r:per_call&${chip}&col=none`)}`);
    await expect(dashboard.labels).toHaveText([/^Bikes/, /^Recipes/]);
    await expect(dashboard.values(dashboard.rows.first())).toHaveText(['$1.18', '$0.39']);

    await openPanel(dashboard, 'Cost per call');
    await dashboard.measurePaneFilter.click();
    await dashboard.thresholdNumber.fill('0.3');
    const entries = await historyLength(page);
    await dashboard.thresholdApply.click();

    await expect(dashboard.measurePane).toHaveCount(0);
    await expect(dashboard.chipWords(dashboard.chips.last())).toHaveText('By rows: Cost per call > 0.3');
    await expect(dashboard.labels).toHaveText([/^Bikes/]);
    expect(stateOf(page)).toContain('c=@rows,gt,0.3,r:per_call');
    expect(await historyLength(page)).toBe(entries + 1);

    await dashboard.chipWords(dashboard.chips.last()).click();
    await expect(dashboard.thresholdNumber).toHaveValue('0.3');
    await expect(dashboard.thresholdOperator('gt')).toHaveAttribute('aria-pressed', 'true');
    await dashboard.thresholdOperator('lt').click();
    await dashboard.thresholdApply.click();

    await expect(dashboard.chipWords(dashboard.chips.last())).toHaveText('By rows: Cost per call < 0.3');
    await expect(dashboard.labels).toHaveText([/^Recipes/]);
    expect(stateOf(page)).toContain('c=@rows,lt,0.3,r:per_call');

    await dashboard.chipWords(dashboard.chips.last()).click();
    await dashboard.thresholdMark.click();
    await dashboard.thresholdApply.click();

    // A row marked has the mark's sign before its label.
    await expect(dashboard.labels).toHaveText([/^Bikes/, /^◇ Recipes/]);
    await expect(page.locator('[data-testid="dashboard.row"].marked')).toHaveCount(1);
    expect(stateOf(page)).toContain('c=~@rows,lt,0.3,r:per_call');

    await dashboard.chipWords(dashboard.chips.last()).click();
    await dashboard.thresholdRemove.click();
    await expect(dashboard.chips).toHaveCount(1);
    await expect(page.locator('[data-testid="dashboard.row"].marked')).toHaveCount(0);
  });
});
