/**
 * One view drawn (F163.3, F160.11): a dashboard address names a view, which the dashboard draws in
 * its card as Rows, a row per value of the By under the All row, each measure's figure in its
 * format; a view in lanes, which their own slice draws, opens on its rows; the view's tab at the
 * global toolbar's left, with no Refresh (F160.7). The card keeps its scroll through Projects and
 * back (F160.2). The figures are the tally's (`TALLY`), on two projects of the spec's own; what a
 * row's figure, its time and the peers' median read is src/lib/dashboard/rows-layout.test.ts's, and
 * the chart's drawing, the color's split and its legend, a label cut to its room, an empty scope and
 * Show all, src/components/dashboard/rows-chart.browser.test.tsx's.
 */

import { test, expect } from '../support/fixtures';
import { TALLY } from '../support/collection';
import { makeUnique } from '../support/helpers';
import { dashboardAddress } from '../support/page-objects/dashboard-page';
import { projectAddress, type Projects } from '../support/projects';
import type { Collection } from '../support/collection';
import type { People } from '../support/people';
import { setDesktopViewport } from '../support/screen';

/** The tally loaded on two projects of the person's: their ids, and the chip that keeps them. */
async function tally(people: People, projects: Projects, collection: Collection) {
  const me = await people.signIn();
  const recipeBox = await projects.make({ name: makeUnique('Recipes'), members: [me.handle!] });
  const bikeLog = await projects.make({ name: makeUnique('Bikes'), members: [me.handle!] });
  await collection.loadScenario('tally', { 'recipe-box': recipeBox, 'bike-log': bikeLog });
  return { recipeBox, bikeLog, chip: `c=project:${[recipeBox, bikeLog].sort().join(',')}` };
}

test.describe('A view', () => {
  test('is drawn as rows: the All row and a row per project, each figure in its format, the headings the By, n and each measure; its tab at the toolbar’s left, with no Refresh', { tag: '@core' }, async ({
    people,
    projects,
    collection,
    shell,
    dashboard,
  }) => {
    const { recipeBox, chip } = await tally(people, projects, collection);
    await shell.open(`${projectAddress(recipeBox)}${dashboardAddress(`t=all&by=project&m=cost.sum&m=calls.count&m=turns.count&${chip}`)}`);

    await expect(dashboard.rows).toHaveCount(2);
    await expect(dashboard.all).toContainText('All · 2');
    await expect(dashboard.allValues).toHaveText(['$2.29', String(TALLY.calls), String(TALLY.turns)]);
    await expect(dashboard.byHeading).toHaveText('Project');
    await expect(dashboard.measureHeadings).toHaveText(['Cost', 'Calls', 'Pilot turns']);
    // By cost, the largest first: the job's project, then the work item's and the chat's.
    await expect(dashboard.labels.first()).toHaveText(/^Bikes/);
    await expect(dashboard.values(dashboard.rows.first())).toHaveText(['$1.18', '3', '1']);
    await expect(dashboard.values(dashboard.rows.last())).toHaveText(['$1.11', '13', '4']);
    await expect(dashboard.times).toHaveCount(0);
    // Neither project has finished, so neither is a peer and no median is drawn.
    await expect(dashboard.medians).toHaveCount(0);

    await expect(dashboard.tab).toHaveText('Project');
    await expect(dashboard.toolbar.getByRole('button', { name: /refresh/i })).toHaveCount(0);
  });

  test('in lanes, which are drawn elsewhere, opens on its rows, no presentation pressed', async ({ page, people, projects, collection, shell, dashboard }) => {
    const { recipeBox, chip } = await tally(people, projects, collection);
    await shell.open(`${projectAddress(recipeBox)}${dashboardAddress(`t=all&by=project&p=lanes&m=cost.sum&m=r:overhead&${chip}&col=source`)}`);

    await expect(dashboard.rows).toHaveCount(2);
    await expect(dashboard.measureHeadings).toHaveText(['Cost', 'Overhead ratio']);
    await expect(dashboard.values(dashboard.rows.first()).first()).toHaveText('$1.18');
    await expect(dashboard.legend).toBeVisible();
    await expect(dashboard.presentation).toHaveText(['Rows', 'Over time', 'Table']);
    expect(await dashboard.presentation.evaluateAll((buttons) => buttons.map((button) => button.getAttribute('aria-pressed')))).toEqual(['false', 'false', 'false']);
    // The rows drawn are the view's own: a press on one's ring opens the view on it.
    await dashboard.rows.first().hover();
    await dashboard.ring(dashboard.rows.first()).click();
    await expect(page).toHaveURL(/&f=project:/);
  });

  test('opened at a state whose chip value holds an escaped & and %, reads the value whole, as the address writes it', async ({ people, projects, collection, shell, dashboard }) => {
    const { recipeBox, chip } = await tally(people, projects, collection);
    const state = `t=all&by=project&m=cost.sum&${chip}&c=effort:x%26y%25z`;
    const reads = dashboard.addressReads();

    await shell.open(`${projectAddress(recipeBox)}${dashboardAddress(state)}`);

    await expect(dashboard.chipWords(dashboard.chips.last())).toHaveText('Effort: x&y%z');
    await expect(dashboard.banner).toHaveCount(0);
    expect(reads()).toContain(state);
  });

  test('keeps its card’s scroll through Projects and back, nothing read again', async ({ page, people, projects, collection, shell, dashboard }) => {
    await setDesktopViewport(page, { width: 1280, height: 500 });
    const { recipeBox, chip } = await tally(people, projects, collection);
    await shell.open(`${projectAddress(recipeBox)}${dashboardAddress(`t=all&by=call&m=cost.sum&${chip}`)}`);
    await expect(dashboard.rows).toHaveCount(TALLY.calls);
    await dashboard.main.evaluate((main) => (main.scrollTop = 150));
    const left = await dashboard.scrollTop();
    expect(left).toBeGreaterThan(100);
    const reads = dashboard.rowsReads();

    await shell.projectsTab.click();
    await expect(dashboard.screen).toBeHidden();
    await shell.dashboardTab.click();
    await expect(dashboard.screen).toBeVisible();

    expect(await dashboard.scrollTop()).toBe(left);
    expect(reads()).toEqual([]);
  });
});
