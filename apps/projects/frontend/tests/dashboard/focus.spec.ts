/**
 * The focus (F164.7), its ring its one control, no chip naming it, on the page: a press on a value's ring
 * opens the view on it, a new entry, the server's entry on the thing with the tab's columns, its color,
 * Relative and what its chart draws, but not the values lit; where its By refuses
 * those columns, the entry's own. One at rest, on the row that holds the focus, on its item in the drawer
 * or in a series its label, drops it, the drill and the chips staying. An opening that fails stands in the
 * banner with its Retry, and one a later move overtakes is let go. Where the ring shows and what a press on
 * it calls are rows-chart-signs.browser.test.tsx's, items-drawer.browser.test.tsx's and
 * series-chart-focus.browser.test.tsx's, its rules focus.test.ts's. The figures are the tally's, on two
 * projects of the spec's own.
 */

import type { Locator, Page, Request } from '@playwright/test';
import type { components } from '@/lib/api/generated/types';
import { apiPath } from '../support/api-routes';
import { test, expect } from '../support/fixtures';
import type { Collection } from '../support/collection';
import { NONE_LEFT } from '../support/dashboard-bounds';
import { makeUnique } from '../support/helpers';
import { holdAnswers } from '../support/network';
import { dashboardAddress } from '../support/page-objects/dashboard-page';
import type { People } from '../support/people';
import { projectAddress, type Projects } from '../support/projects';

type Rows = components['schemas']['RowsResponseSchema.b67cf98'];

/** The tally loaded on two projects of the person's: the first's id, their names, and the chip that keeps both. */
async function tally(people: People, projects: Projects, collection: Collection) {
  const me = await people.signIn();
  const ids: string[] = [];
  const names = [makeUnique('Recipes'), makeUnique('Bikes')];
  for (const name of names) ids.push(await projects.make({ name, members: [me.handle!] }));
  await collection.loadScenario('tally', { 'recipe-box': ids[0], 'bike-log': ids[1] });
  return { recipes: ids[0], names, chip: `c=project:${[...ids].sort().join(',')}` };
}

/** The rows of `state` as the server answers them. */
async function answered(page: Page, backendUrl: string, state: string): Promise<Rows['rows']> {
  const response = await page.request.get(`${backendUrl}/api/projects/ui/dashboard/rows`, { params: { state } });
  expect(response.status(), await response.text()).toBe(200);
  return ((await response.json()) as Rows).rows;
}

const historyLength = (page: Page) => page.evaluate(() => history.length);

/** The state the address names, its tab's id read off. */
const stateOf = (page: Page) => decodeURIComponent(new URL(page.url()).hash.replace(/^#dash\/[^/=]+\//, ''));

const SPICES = '#2 Sort the spices';
const CHAT = 'Project chat';
const RIDES = '#2 Tidy the ride notes';

test.describe('A row’s ring', () => {
  test('opens the view on its value, a new entry: the server’s entry on it with the tab’s columns, color, Relative and look, its rows read once; Back brings back the view with the values it lit', { tag: ['@core', '@flow'] }, async ({
    page,
    backendUrl,
    people,
    projects,
    collection,
    shell,
    dashboard,
  }) => {
    const { recipes, names, chip } = await tally(people, projects, collection);
    const state = `t=all&by=psession&m=calls.count&m=r:per_call&${chip}&col=source&rel=1&mk=model&dw=band:off&roll=5,5&lit=work`;
    await shell.open(`${projectAddress(recipes)}${dashboardAddress(state)}`);
    await dashboard.settled();
    const spices = String((await answered(page, backendUrl, state)).find((row) => row.label === SPICES)!.key);
    const row = dashboard.row(SPICES);
    const [entries, rows, reads] = [await historyLength(page), dashboard.rowsReads(), dashboard.dashboardReads()];

    await row.hover();
    await dashboard.ring(row).click();

    await expect(dashboard.labels).toHaveText(['Turn 1 · brief', 'Turn 2 · continuation']);
    const opened = stateOf(page);
    expect(opened.replace(/^t=wk(,[^&]+)+&/, 't=wk&')).toBe(
      `t=wk&by=pturn&m=calls.count&m=r:per_call&dr=project:${recipes}@project&dr=psession:${spices}@psession&col=source&f=psession:${spices}&rel=1&mk=model&dw=band:off&roll=5,5`,
    );
    expect(await historyLength(page)).toBe(entries + 1);
    await expect(dashboard.chips).toHaveCount(0);
    await expect(dashboard.pathValues).toHaveText([names[0], SPICES]);
    // Every row holds it, so none has its ring; and a turn is no focus.
    await dashboard.rows.first().hover();
    await expect(dashboard.ring(dashboard.rows)).toHaveCount(0);
    expect(new Set(rows()).size).toBe(1);
    // The thing's name is the row's: it is not looked up.
    expect(reads().filter((read) => read.startsWith(apiPath('/api/projects/ui/dashboard/values')) && read.endsWith(' psession'))).toEqual([]);

    await page.goBack();
    await expect(dashboard.labels).toHaveCount(3);
    expect(stateOf(page)).toBe(state);
  });

  test('at rest stands on the row that holds the focus, first whatever its figure, and on its item in the drawer, and its label in a series names it; each drops it, the drill and the chips staying, a new entry; an item’s ring opens the view on it, the drawer closed', { tag: '@flow' }, async ({
    page,
    backendUrl,
    people,
    projects,
    collection,
    shell,
    dashboard,
  }) => {
    const { recipes, chip } = await tally(people, projects, collection);
    const rest = `m=cost.sum&dr=project:${recipes}@project&${chip}&col=none`;
    const bySession = `t=all&by=psession&${rest}`;
    await shell.open(`${projectAddress(recipes)}${dashboardAddress(bySession)}`);
    await dashboard.settled();
    const chat = String((await answered(page, backendUrl, bySession))[1].key);
    await expect(dashboard.labels).toHaveText([SPICES, CHAT]);
    /** The focus dropped by a press on `control`: a new entry, the view at `left`. */
    const dropped = async (control: Locator, left: string) => {
      const entries = await historyLength(page);
      await control.click();
      await expect.poll(() => stateOf(page)).toBe(left);
      expect(await historyLength(page)).toBe(entries + 1);
    };

    await dashboard.go(dashboardAddress(`${bySession}&f=psession:${chat}`));
    await expect(dashboard.labels).toHaveText([CHAT, SPICES]);
    await expect(dashboard.chips).toHaveCount(1);
    const ring = dashboard.ring(dashboard.row(CHAT));
    await expect(ring).toBeVisible();
    await dropped(ring, bySession);
    await expect(dashboard.labels).toHaveText([SPICES, CHAT]);
    await expect(ring).toBeHidden();
    await expect(dashboard.chips).toHaveCount(1);

    const listed = `${bySession}&d=items&ig=psession`;
    const item = dashboard.drawerItem(CHAT);
    await dashboard.go(dashboardAddress(`${listed}&f=psession:${chat}`));
    await expect(dashboard.ring(item)).toBeVisible();
    await dropped(dashboard.ring(item), listed);
    await expect(dashboard.drawerNames).toHaveText([SPICES, CHAT]);

    const inOrder = `t=all&by=psession&p=order&${rest}`;
    await dashboard.go(dashboardAddress(`${inOrder}&f=psession:${chat}`));
    await expect(dashboard.focusLabels).toHaveText([/^◎ Project chat, [\d.]+×$/]);
    await dropped(dashboard.focusLabels, inOrder);
    await expect(dashboard.focusLabels).toHaveCount(0);

    await dashboard.go(dashboardAddress(listed));
    await expect(dashboard.drawerNames).toHaveText([SPICES, CHAT]);
    await item.hover();
    await dashboard.ring(item).click();
    await expect(dashboard.pathValues.last()).toHaveText(CHAT);
    expect(stateOf(page)).toMatch(new RegExp(`&f=psession:${chat}$`));
    await expect(dashboard.drawer).toHaveCount(0);
  });

  test('where the entry’s By refuses every column the tab shows, opens on the entry’s own', { tag: '@wire' }, async ({ page, backendUrl, people, projects, collection, shell, dashboard }) => {
    const { recipes, chip } = await tally(people, projects, collection);
    const errand = String((await answered(page, backendUrl, `t=all&by=errand&m=cost.sum&${chip}&col=none`)).find((row) => row.label!.startsWith('Sort the spices'))!.key);
    // No chip of a project keeps a unit of work by itself.
    const state = (measures: string) => `t=all&by=errand&${measures}&c=errand:${errand}&col=none`;
    await shell.open(`${projectAddress(recipes)}${dashboardAddress(state('m=units.count'))}`);
    await dashboard.settled();
    const row = dashboard.rows;
    await row.hover();
    await dashboard.ring(row).click();

    // A conversation holds no unit of work.
    await expect(dashboard.measureHeadings).toHaveText(['Cost', 'Cache misses']);
    expect(stateOf(page)).toMatch(new RegExp(`&by=conversation&m=cost\\.sum&m=misses\\.sum&.*&f=errand:${errand}$`));
    await expect(dashboard.refused).toHaveCount(0);

    // One of them taken, they stay, the card naming the one refused.
    await dashboard.go(dashboardAddress(state('m=units.count&m=calls.count')));
    await expect(dashboard.measureHeadings).toHaveText(['Work units', 'Calls']);
    await row.hover();
    await dashboard.ring(row).click();
    await expect(dashboard.refused).toBeVisible();
    await expect(dashboard.measureHeadings).toHaveText(['Work units', 'Calls']);
    expect(stateOf(page)).toContain('&by=conversation&m=units.count&m=calls.count&');
  });

  test('an opening refused stands in the banner, the view staying, until its Retry; one a later move overtakes, or another screen, is let go', { tag: '@cache' }, async ({
    page,
    people,
    projects,
    collection,
    shell,
    dashboard,
    dashboardBounds,
  }) => {
    const { recipes, chip } = await tally(people, projects, collection);
    const state = `t=all&by=psession&m=cost.sum&${chip}&col=none`;
    await shell.open(`${projectAddress(recipes)}${dashboardAddress(state)}`);
    await dashboard.settled();
    await dashboardBounds.set({ timeout_seconds: NONE_LEFT });
    const row = dashboard.row(SPICES);
    await row.hover();
    await dashboard.ring(row).click();

    await expect(dashboard.banner).toBeVisible();
    expect(stateOf(page)).toBe(state);
    await expect(dashboard.labels).toHaveCount(3);
    await expect(dashboard.card).toHaveAttribute('aria-busy', 'false');

    await dashboardBounds.set({});
    await dashboard.retry.click();
    await expect(dashboard.labels).toHaveText(['Turn 1 · brief', 'Turn 2 · continuation']);
    await expect(dashboard.banner).toHaveCount(0);

    await page.goBack();
    await expect(dashboard.labels).toHaveCount(3);
    const land = await holdAnswers(page, '/api/projects/ui/dashboard/address', 'state=f%3D*');
    const isOpening = (request: Request) => new URL(request.url()).searchParams.get('state')?.startsWith('f=') === true;
    /** A press on the row's ring, whose read, on its way, the page cancels as `overtake` moves on. */
    const overtaken = async (overtake: () => Promise<unknown>) => {
      const asked = page.waitForRequest(isOpening);
      await row.hover();
      await dashboard.ring(row).click();
      const opening = await asked;
      await expect(dashboard.card).toHaveAttribute('aria-busy', 'true');
      const cancelled = page.waitForEvent('requestfailed', (request) => request === opening);
      await overtake();
      expect((await cancelled).failure()?.errorText).toContain('ERR_ABORTED');
    };
    await overtaken(() => shell.projectsTab.click());
    await expect(dashboard.screen).toBeHidden();
    await shell.dashboardTab.click();
    await expect(dashboard.card).toHaveAttribute('aria-busy', 'false');
    expect(stateOf(page)).toBe(state);

    await overtaken(() => dashboard.measure('Cost').sort.click());
    await land();
    await expect(dashboard.labels.last()).toHaveText(RIDES);
    await expect(dashboard.card).toHaveAttribute('aria-busy', 'false');
    expect(stateOf(page)).toBe(`${state}&o=asc,cost.sum`);
  });
});
