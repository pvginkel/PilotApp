/**
 * The focus's ring (F164.7), its one control, no chip naming it. On the rows a value of a part a view can
 * be opened on, as the catalogue says, has it under the pointer and by the keyboard, and the rows that
 * hold the focus stand first with it at rest; in a series the focus is ringed, its label the control,
 * one for neighbouring points. A press on a value's ring opens the view on it: a new entry, the server's
 * entry on the thing with the tab's columns, its color, Relative and what its chart draws, but neither the
 * values lit nor the presentation; where its By refuses those columns, the entry's own. One at rest drops
 * it, the drill and the chips staying. An opening that fails stands in the banner with its Retry, and one
 * a later move overtakes is let go. The rules' own spec is `focus-rules.spec.ts`. The figures are the
 * tally's and the weeks', on two projects of the spec's own.
 */

import type { Locator, Page } from '@playwright/test';
import type { components } from '@/lib/api/generated/types';
import { test, expect } from '../support/fixtures';
import type { Collection } from '../support/collection';
import { NONE_LEFT } from '../support/dashboard-bounds';
import { makeUnique } from '../support/helpers';
import { slowNetwork } from '../support/network';
import { dashboardAddress } from '../support/page-objects/dashboard-page';
import type { People } from '../support/people';
import { projectAddress, type Projects } from '../support/projects';
import { setDesktopViewport } from '../support/screen';

type Rows = components['schemas']['RowsResponseSchema.b67cf98'];

const DROPS = 'The focus. A click drops it; the drill path and the filters stay';

/** The scenario loaded on two projects of the person's, the first's and the second's id, and the chip that keeps both. */
async function load(people: People, projects: Projects, collection: Collection, scenario: 'tally' | 'weeks') {
  const me = await people.signIn();
  const ids: string[] = [];
  const names = [makeUnique('Recipes'), makeUnique('Bikes')];
  for (const name of names) ids.push(await projects.make({ name, members: [me.handle!] }));
  await collection.loadScenario(scenario, { 'recipe-box': ids[0], 'bike-log': ids[1] });
  return { recipes: ids[0], bikes: ids[1], names, chip: `c=project:${[...ids].sort().join(',')}` };
}

/** The rows of `state` as the server answers them. */
async function answered(page: Page, backendUrl: string, state: string): Promise<Rows['rows']> {
  const response = await page.request.get(`${backendUrl}/api/dashboard/rows`, { params: { state } });
  expect(response.status(), await response.text()).toBe(200);
  return ((await response.json()) as Rows).rows;
}

const historyLength = (page: Page) => page.evaluate(() => history.length);

/** The state the address names, its tab's id read off. */
const stateOf = (page: Page) => decodeURIComponent(new URL(page.url()).hash.replace(/^#dash\/[^/=]+\//, ''));

const box = async (locator: Locator) => (await locator.boundingBox())!;

const SPICES = '#2 Sort the spices';
const RIDES = '#2 Tidy the ride notes';

test.describe('A row’s ring', () => {
  test('shows under the pointer and opens the view on its value, a new entry: the server’s entry on it with the tab’s columns, color, Relative and look, its rows read once; Back brings back the view with the values it lit', { tag: '@core' }, async ({
    page,
    backendUrl,
    people,
    projects,
    collection,
    shell,
    dashboard,
  }) => {
    const { recipes, names, chip } = await load(people, projects, collection, 'tally');
    const state = `t=all&by=psession&m=calls.count&m=r:per_call&${chip}&col=source&rel=1&mk=model&dw=band:off&roll=5,5&lit=work`;
    await shell.open(`${projectAddress(recipes)}${dashboardAddress(state)}`);
    await dashboard.settled();
    const spices = String((await answered(page, backendUrl, state)).find((row) => row.label === SPICES)!.key);
    const row = dashboard.row(SPICES);
    await expect(dashboard.ring(dashboard.rows)).toHaveCount(3);
    await expect(dashboard.ring(row)).toBeHidden();
    const [entries, rows, reads] = [await historyLength(page), dashboard.rowsReads(), dashboard.dashboardReads()];

    await row.hover();
    await expect(dashboard.ring(row)).toBeVisible();
    await expect(dashboard.ring(dashboard.row(RIDES))).toBeHidden();
    await expect(dashboard.ring(row)).toHaveAccessibleName('Focus on this Pilot session: open the view on it');
    // Over the ring its title stands in the place of the pointer's panel.
    await expect(dashboard.tip).toBeVisible();
    await dashboard.ring(row).hover();
    await expect(dashboard.tip).toBeHidden();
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
    expect(reads().filter((read) => read.startsWith('/api/dashboard/values') && read.endsWith(' psession'))).toEqual([]);

    await page.goBack();
    await expect(dashboard.labels).toHaveCount(3);
    expect(stateOf(page)).toBe(state);
  });

  test('at rest stands on the row that holds the focus, first whatever its figure, and drops it, the drill and the chips staying, a new entry', async ({
    page,
    backendUrl,
    people,
    projects,
    collection,
    shell,
    dashboard,
  }) => {
    const { recipes, chip } = await load(people, projects, collection, 'tally');
    const rest = `m=cost.sum&dr=project:${recipes}@project&${chip}&col=none`;
    const rows = await (async () => {
      await shell.open(`${projectAddress(recipes)}${dashboardAddress(`t=all&by=psession&${rest}`)}`);
      await dashboard.settled();
      return answered(page, backendUrl, `t=all&by=psession&${rest}`);
    })();
    await expect(dashboard.labels).toHaveText([SPICES, 'Project chat']);
    const chat = String(rows[1].key);

    await dashboard.go(dashboardAddress(`t=all&by=psession&${rest}&f=psession:${chat}`));

    await expect(dashboard.labels).toHaveText(['Project chat', SPICES]);
    const ring = dashboard.ring(dashboard.row('Project chat'));
    await expect(ring).toBeVisible();
    await expect(ring).toHaveAccessibleName(DROPS);
    await expect(dashboard.ring(dashboard.row(SPICES))).toBeHidden();
    await expect(dashboard.chips).toHaveCount(1);
    const entries = await historyLength(page);

    await ring.click();

    await expect(dashboard.labels).toHaveText([SPICES, 'Project chat']);
    expect(stateOf(page)).toBe(`t=all&by=psession&${rest}`);
    expect(await historyLength(page)).toBe(entries + 1);
    await expect(ring).toBeHidden();
  });

  test('is reached from its row by the keyboard, and pressed there drills nowhere; a value of a part with no things has none', async ({ page, people, projects, collection, shell, dashboard }) => {
    const { recipes, bikes, chip } = await load(people, projects, collection, 'tally');
    await shell.open(`${projectAddress(recipes)}${dashboardAddress(`t=all&by=conversation&m=cost.sum&${chip}&col=none`)}`);
    await dashboard.settled();
    await dashboard.rows.first().hover();
    await expect(dashboard.ring(dashboard.rows)).toHaveCount(0);
    await dashboard.go(dashboardAddress(`t=all&by=project&m=cost.sum&${chip}&col=none`));
    await expect(dashboard.rows).toHaveCount(2);

    // The costliest first, the bikes' project.
    const row = dashboard.rows.first();
    await row.focus();
    await page.keyboard.press('Tab');
    await expect(dashboard.ring(row)).toBeFocused();
    await expect(dashboard.ring(row)).toBeVisible();
    await page.keyboard.press('Enter');

    await expect.poll(() => stateOf(page)).toMatch(new RegExp(`&f=project:${bikes}$`));
    expect(stateOf(page)).toContain(`&dr=project:${bikes}@project&`);
    await expect(dashboard.chips).toHaveCount(0);
  });

  test('where the entry’s By refuses every column the tab shows, opens on the entry’s own', async ({ page, backendUrl, people, projects, collection, shell, dashboard }) => {
    const { recipes, chip } = await load(people, projects, collection, 'tally');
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

  test('an opening refused stands in the banner, the view staying, until its Retry; one a later move overtakes, or another screen, is let go', async ({
    page,
    people,
    projects,
    collection,
    shell,
    dashboard,
    dashboardBounds,
  }) => {
    const { recipes, chip } = await load(people, projects, collection, 'tally');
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
    const restore = await slowNetwork(page, 1500);
    /** A press on the row's ring, whose read the page cancels as `overtake` moves on. */
    const overtaken = async (overtake: () => Promise<unknown>) => {
      await row.hover();
      await dashboard.ring(row).click();
      await expect(dashboard.card).toHaveAttribute('aria-busy', 'true');
      const cancelled = page.waitForEvent('requestfailed', (request) => new URL(request.url()).searchParams.get('state')?.startsWith('f=') === true);
      await overtake();
      await cancelled;
    };
    await overtaken(() => shell.projectsTab.click());
    await expect(dashboard.screen).toBeHidden();
    await shell.dashboardTab.click();
    await expect(dashboard.card).toHaveAttribute('aria-busy', 'false');
    expect(stateOf(page)).toBe(state);

    await overtaken(() => dashboard.measure('Cost').sort.click());
    await restore();
    await expect(dashboard.labels.last()).toHaveText(RIDES);
    await expect(dashboard.card).toHaveAttribute('aria-busy', 'false');
    expect(stateOf(page)).toBe(`${state}&o=asc,cost.sum`);
  });
});

test.describe('In a series', () => {
  test('the focus is ringed at each point that holds it, neighbours sharing a label, which the plot’s own press gives way to: a press drops the focus and drills nowhere', async ({
    page,
    backendUrl,
    people,
    projects,
    collection,
    shell,
    dashboard,
  }) => {
    await setDesktopViewport(page, { width: 1280, height: 1100 });
    const { recipes, bikes, chip } = await load(people, projects, collection, 'weeks');
    // The bike log's chats, one a week, each on the five days of its week that hold work.
    const chats = (await answered(page, backendUrl, `t=all&by=psession&m=calls.count&${chip}&c=source:chat&col=none`)).sort((a, b) => a.at!.localeCompare(b.at!));
    expect(chats).toHaveLength(4);
    const second = chats[1];
    const state = `t=all&by=project&p=time,day&m=calls.count&m=calls.max.psession&dr=project:${bikes}@project&${chip}&col=none&dw=dots:none`;
    await shell.open(`${projectAddress(recipes)}${dashboardAddress(`${state.replace('&dw=', `&f=psession:${String(second.key)}&dw=`)}`)}`);
    await dashboard.settled();
    await expect(dashboard.seriesPanels).toHaveCount(2);

    // On the second week's days, the sixth to the tenth of twenty, one label for the days it stands over, none over another.
    await expect(dashboard.focusLabels).toHaveText(Array(4).fill(/^◎ Project chat, [\d.]+×$/));
    const [first, next] = [await box(dashboard.focusLabels.nth(0)), await box(dashboard.focusLabels.nth(1))];
    expect(next.x).toBeGreaterThan(first.x + first.width);
    const rings = dashboard.seriesPanel(0).focusRings;
    expect(await rings.evaluate((path) => path.getAttribute('d')!.split('M').length - 1)).toBe(5);
    const surface = await box(dashboard.seriesSurface);
    const [from, to] = await rings.evaluate((path) => {
      const { x, width } = (path as SVGPathElement).getBBox();
      return [x + 9, x + width - 9];
    });
    const left = (await box(dashboard.series)).x;
    expect(left + from).toBeCloseTo(surface.x + (5.5 * surface.width) / 20, 0);
    expect(left + to).toBeCloseTo(surface.x + (9.5 * surface.width) / 20, 0);

    await page.mouse.move(surface.x + (6.5 * surface.width) / 20, surface.y + 60, { steps: 3 });
    await expect(dashboard.tipHeads.first()).toHaveText(/^◎ /);
    await page.mouse.move(surface.x + (12.5 * surface.width) / 20, surface.y + 60, { steps: 3 });
    await expect(dashboard.tipHeads.first()).not.toHaveText(/◎/);

    // A gesture draws the label with the rest of the plot.
    const label = dashboard.focusLabels.first();
    const was = await box(label);
    await dashboard.windowTool('in').click();
    await expect.poll(async () => (await box(label)).x).not.toBeCloseTo(was.x, 0);
    const entries = await historyLength(page);

    await label.hover();
    await expect(dashboard.tip).toBeHidden();
    await label.click();

    await expect(dashboard.focusLabels).toHaveCount(0);
    await expect(rings).toHaveCount(0);
    expect(stateOf(page)).toBe(state);
    expect(await historyLength(page)).toBe(entries + 1);
  });
});
