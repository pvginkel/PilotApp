/**
 * The view's time in the global toolbar (F162.1, F162.2) on the real stack: a time picked in its
 * popover, of the catalogue's ranges and quota weeks as the server has them, is a new entry (F160.4),
 * the drawer's row let go, and reads the view again, its title the time that answer read. What the
 * picker draws, and a range typed or picked on its calendar, is
 * src/components/dashboard/time-picker.browser.test.tsx's. The figures are the tally's (`TALLY`), on
 * two projects of the spec's own, over the 4,040 s before its load.
 */

import type { Page } from '@playwright/test';
import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';
import { dashboardAddress } from '../support/page-objects/dashboard-page';
import { projectAddress } from '../support/projects';
import type { components } from '@/lib/api/generated/types';

type Catalogue = components['schemas']['CatalogueResponseSchema.b67cf98'];

const historyLength = (page: Page) => page.evaluate(() => history.length);

/** The time part of the address. */
const timeOf = (page: Page) => new URL(page.url()).hash.match(/[/&]t=([^&]*)/)?.[1];

test.describe('The view’s time', () => {
  test('a range picked is a new entry, lets go of the row selected for the drawer and reads the view again, its title the time it reads; a quota week picked is written by its start, and Back goes back over the pick', { tag: ['@core', '@flow'] }, async ({
    page,
    backendUrl,
    people,
    projects,
    collection,
    shell,
    dashboard,
  }) => {
    const me = await people.signIn();
    const recipeBox = await projects.make({ name: makeUnique('Recipes'), members: [me.handle!] });
    const bikeLog = await projects.make({ name: makeUnique('Bikes'), members: [me.handle!] });
    await collection.loadScenario('tally', { 'recipe-box': recipeBox, 'bike-log': bikeLog });
    const chip = `c=project:${[recipeBox, bikeLog].sort().join(',')}`;
    const response = await page.request.get(`${backendUrl}/api/projects/ui/dashboard/catalogue?part=time`);
    expect(response.status(), await response.text()).toBe(200);
    // Newest first, the running one.
    const [running] = ((await response.json()) as Catalogue).quota_weeks!;
    await shell.open(`${projectAddress(recipeBox)}${dashboardAddress(`t=all&by=project&m=cost.sum&${chip}&sel=${recipeBox}`)}`);
    await expect(dashboard.allValues).toHaveText(['$2.29']);
    expect(page.url()).toContain(`sel=${recipeBox}`);

    await dashboard.time.click();
    const entries = await historyLength(page);
    const reads = dashboard.rowsReads();
    await dashboard.ranges.filter({ hasText: 'Last 2 days' }).click();
    await expect(dashboard.timePicker).toHaveCount(0);
    await expect(dashboard.timeWords).toHaveText('Last 2 days');
    await expect.poll(() => timeOf(page)).toBe('d2');
    expect(page.url()).not.toContain('sel=');
    expect(await historyLength(page)).toBe(entries + 1);
    await expect.poll(() => reads().some((state) => state.startsWith('t=d2&'))).toBe(true);
    await expect(dashboard.allValues).toHaveText(['$2.29']);
    await expect(dashboard.time).toHaveAttribute('title', /^[A-Z][a-z]{2} \d+ [A-Z][a-z]{2} \d{4} 00:00 – now, Europe\/Amsterdam$/);

    await dashboard.time.click();
    await dashboard.weeks.first().click();
    await expect.poll(() => timeOf(page)).toBe(`wk,${encodeURIComponent(running.starts_at)}`);
    await expect(dashboard.timeWords).toHaveText(/^Quota week /);

    await page.goBack();
    await expect(dashboard.timeWords).toHaveText('Last 2 days');
  });
});
