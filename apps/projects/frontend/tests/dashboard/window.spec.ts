/**
 * A series' window (F164.5) on the page: a drag over the plot, a right-button drag, the wheel and the
 * tools in the card's bar each write it once, as they end, in place of the entry, and ask nothing, the
 * window being a slice of what was loaded; Undo goes back over the zooms; a click goes into the day in
 * view. The window and its Undo stay with their tab, and a reload brings the window back alone
 * (F160.10); it goes with the place it lies in; the walk's event leaves it, and a gesture under way,
 * alone (F160.6). What each gesture draws by hand and which window it comes to is
 * `src/hooks/use-chart-window.browser.test.tsx`'s, the tools' `window-tools.browser.test.tsx`'s and the
 * rules `src/lib/dashboard/window.test.ts`'s and `series-window.test.ts`'s. The figures are the weeks'
 * and the tally's, on projects of the spec's own.
 */

import type { Locator, Page } from '@playwright/test';
import type { components } from '@/lib/api/generated/types';
import { figure } from '@/lib/dashboard/figures';
import { COLLECTION } from '@/lib/channel-names';
import { test, expect } from '../support/fixtures';
import { TALLY, type Collection } from '../support/collection';
import { shellHeard, topPage } from '../support/framed-page';
import { makeUnique } from '../support/helpers';
import { waitForSseEvent } from '../support/helpers/test-events';
import { historyLength } from '../support/history';
import { dashboardAddress, stateOf, type DashboardPage } from '../support/page-objects/dashboard-page';
import type { People } from '../support/people';
import type { Projects } from '../support/projects';
import { setDesktopViewport } from '../support/screen';

type Series = components['schemas']['SeriesResponseSchema.7edbcdf'];

/** The days of the weeks that hold work. */
const DAYS = 20;

const TALL = { width: 1500, height: 1100 };

/** The scenario loaded on two projects of the person's, and the chip that keeps them; `more` loads the tally on two more, under the chip `four` that keeps them all. */
async function load(people: People, projects: Projects, collection: Collection, scenario: 'tally' | 'weeks') {
  const me = await people.signIn();
  const ids: string[] = [];
  for (const name of ['Recipes', 'Bikes', 'Pantry', 'Rides']) ids.push(await projects.make({ name: makeUnique(name), members: [me.handle!] }));
  await collection.loadScenario(scenario, { 'recipe-box': ids[0], 'bike-log': ids[1] });
  const chipOf = (kept: string[]) => `c=project:${[...kept].sort().join(',')}`;
  return { chip: chipOf(ids.slice(0, 2)), four: chipOf(ids), more: () => collection.loadScenario('tally', { 'recipe-box': ids[2], 'bike-log': ids[3] }) };
}

async function answered(page: Page, backendUrl: string, state: string): Promise<Series> {
  const response = await page.request.get(`${backendUrl}/api/projects/ui/dashboard/series`, { params: { state } });
  expect(response.status(), await response.text()).toBe(200);
  return (await response.json()) as Series;
}

/** The window of the days from `first` to `last` of `points`, as the address writes it. */
const windowOf = ({ points }: Series, first: number, last: number) => `z=${Date.parse(points[first].starts_at!) / 1000},${Date.parse(points[last].ends_at!) / 1000}`;

const box = async (locator: Locator) => (await locator.boundingBox())!;

/** The x of the place `at` of the plot, `count` points across it, and a y over the first panel. */
async function placeOn(dashboard: DashboardPage, at: number, count: number): Promise<[number, number]> {
  const { x, y, width } = await box(dashboard.seriesSurface);
  return [Math.round(x + (at * width) / count), Math.round(y + 120)];
}

interface Seen {
  addresses: string[];
  changes: number;
}

/**
 * What the page does from the call on, read by the answer: the addresses it writes, by a new entry or in
 * place of one, and how often it changes the card but for the plot, the panel by the pointer and the
 * words of what is in view, which a gesture draws by hand.
 */
async function watch(page: Page): Promise<() => Promise<Seen>> {
  await topPage(page).evaluate(() => {
    const addresses: string[] = [];
    Object.assign(window, { addresses });
    for (const move of ['pushState', 'replaceState'] as const) {
      const own = history[move].bind(history);
      history[move] = (state, unused, url) => {
        if (url != null) addresses.push(`${move} ${String(url).split('&').at(-1)}`);
        own(state, unused, url);
      };
    }
  });
  await page.evaluate(() => {
    const seen = { changes: 0 };
    Object.assign(window, { seen });
    const byHand = ['dashboard.series', 'dashboard.tip', 'dashboard.window.words'].map((id) => `[data-testid="${id}"]`).join(', ');
    new MutationObserver((records) => {
      seen.changes += records.filter(({ target }) => !(target instanceof Element && target.closest(byHand) !== null)).length;
    }).observe(document.querySelector('[data-testid="dashboard.card"]')!, { subtree: true, childList: true, attributes: true, characterData: true });
  });
  return async () => {
    await shellHeard(page);
    const addresses = await topPage(page).evaluate(() => (window as unknown as Seen).addresses);
    return { addresses, ...(await page.evaluate(() => (window as unknown as { seen: { changes: number } }).seen)) };
  };
}

/** The weeks by the day, two projects of theirs under one chip, their cost over the median cost of a turn. */
async function byDay(page: Page, backendUrl: string, { people, projects, collection }: { people: People; projects: Projects; collection: Collection }) {
  const { chip, ...more } = await load(people, projects, collection, 'weeks');
  const state = `t=all&by=project&p=time,day&m=cost.sum&m=cost.median.pturn&${chip}&col=source`;
  const answer = await answered(page, backendUrl, state);
  expect(answer.points).toHaveLength(DAYS);
  return { chip, state, answer, ...more };
}

/** The view `state` open and standing where it stays. */
async function open(shell: { open: (to: string) => Promise<unknown> }, dashboard: DashboardPage, state: string, panels = 2) {
  await shell.open(dashboardAddress(state));
  await dashboard.settled();
  await expect(dashboard.seriesPanels).toHaveCount(panels);
}

test.describe('The window', () => {
  test('is moved by a drag, a right-button drag, the wheel and the tools, each written once, as it ends, in place of the entry, and asks nothing; Undo goes back over the zooms, and a click goes into the day in view, the window gone', { tag: ['@core', '@flow'] }, async ({
    page,
    backendUrl,
    people,
    projects,
    collection,
    shell,
    dashboard,
  }) => {
    await setDesktopViewport(page, TALL);
    const { state, answer } = await byDay(page, backendUrl, { people, projects, collection });
    await open(shell, dashboard, state);
    await dashboard.hears();
    await expect(dashboard.undoZoom).toHaveCount(0);
    const reads = dashboard.dashboardReads();
    const seen = await watch(page);
    const entries = await historyLength(page);
    const at = (first: number, last: number) => expect.poll(() => stateOf(page)).toBe(`${state}&${windowOf(answer, first, last)}`);

    await page.mouse.move(...(await placeOn(dashboard, 4.4, DAYS)));
    await page.mouse.down();
    await page.mouse.move(...(await placeOn(dashboard, 9.6, DAYS)), { steps: 5 });
    await expect(dashboard.brush).toHaveCount(1);
    expect(await seen()).toEqual({ addresses: [], changes: 0 });
    await page.mouse.up();
    await at(4, 9);
    expect((await seen()).addresses).toEqual([`replaceState ${windowOf(answer, 4, 9)}`]);

    // A day later, which is no zoom.
    await page.mouse.move(...(await placeOn(dashboard, 2.5, 6)));
    await page.mouse.down({ button: 'right' });
    await page.mouse.move(...(await placeOn(dashboard, 1.5, 6)), { steps: 5 });
    await page.mouse.up({ button: 'right' });
    await at(5, 10);
    expect((await seen()).addresses.slice(1)).toEqual([`replaceState ${windowOf(answer, 5, 10)}`]);

    // A notch of the wheel, whose turn a tool pressed at once ends: it finds the window written, and zooms from there.
    await page.keyboard.down('Control');
    await page.mouse.wheel(0, -100);
    await page.keyboard.up('Control');
    await expect(dashboard.inViewWords).toHaveText(/ · 4 of 20 days \(zoomed\)$/);
    await dashboard.windowTool('in').click();
    await expect(dashboard.inViewWords).toHaveText(/ · 2 of 20 days \(zoomed\)$/);
    expect((await seen()).addresses).toHaveLength(4);

    await expect(dashboard.undoZoom).toHaveAttribute('title', /\(3 steps\)/);
    await dashboard.undoZoom.click();
    await dashboard.undoZoom.click();
    await at(5, 10);
    await dashboard.undoZoom.click();
    await expect.poll(() => stateOf(page)).toBe(state);
    await expect(dashboard.undoZoom).toHaveCount(0);
    await expect(dashboard.windowTool('fit')).toHaveAttribute('title', 'Fit: The whole axis');

    // Under the pointer stands the day in view, and a click there drills into it, its window gone with the place it leaves.
    await dashboard.windowTool('in').click();
    await at(5, 14);
    expect(await historyLength(page)).toBe(entries);
    await page.mouse.move(...(await placeOn(dashboard, 1.5, 10)));
    expect((await dashboard.tipLines())[0]).toContain(`Cost: ${figure('usd', answer.points[6].values[0])}`);
    expect(reads()).toEqual([]);
    await page.mouse.click(...(await placeOn(dashboard, 1.5, 10)));
    await expect(dashboard.seriesCaption).toHaveText('Hour of day');
    const day = String(answer.points[6].key);
    expect(await stateOf(page)).toBe(state.replace('t=all', `t=c,${day},${day}`).replace('time,day', 'time,hod'));
    await expect(dashboard.windowTools).toHaveCount(0);
  });

  test('stays with the tab: another tab and back brings it with its Undo, a reload brings it with none; a tab closed and opened again by Back has none', { tag: '@persist' }, async ({ page, backendUrl, people, projects, collection, shell, dashboard }) => {
    await setDesktopViewport(page, TALL);
    const { state, answer } = await byDay(page, backendUrl, { people, projects, collection });
    await open(shell, dashboard, state);
    await dashboard.windowTool('in').click();
    await expect(dashboard.undoZoom).toHaveCount(1);
    const zoomed = `${state}&${windowOf(answer, 5, 14)}`;

    await dashboard.newView.click();
    await expect(dashboard.panel).toBeVisible();
    await dashboard.lineTabs.first().click();
    await expect(dashboard.undoZoom).toHaveCount(1);
    expect(await stateOf(page)).toBe(zoomed);

    await dashboard.lineTabs.first().getByTestId('dashboard.tabs.tab.close').click();
    await expect(dashboard.panel).toBeVisible();
    await page.goBack();
    await page.goBack();
    await expect(dashboard.inViewWords).toHaveText(/ · 10 of 20 days \(zoomed\)$/);
    await expect(dashboard.undoZoom).toHaveCount(0);

    await dashboard.windowTool('in').click();
    await expect(dashboard.undoZoom).toHaveCount(1);
    const left = await stateOf(page);
    await page.reload();
    await expect(dashboard.inViewWords).toHaveText(/ of 20 days \(zoomed\)$/);
    expect(await stateOf(page)).toBe(left);
    await expect(dashboard.undoZoom).toHaveCount(0);
  });

  test('goes with the place it lies in, at a new time, chip or grain, and stays at a new color or measure; Back brings it again', { tag: '@flow' }, async ({ page, backendUrl, people, projects, collection, shell, dashboard }) => {
    await setDesktopViewport(page, TALL);
    const { state, answer } = await byDay(page, backendUrl, { people, projects, collection });
    await open(shell, dashboard, state);
    await dashboard.windowTool('in').click();
    const zoom = windowOf(answer, 5, 14);
    await expect.poll(() => stateOf(page)).toBe(`${state}&${zoom}`);

    await dashboard.color.click();
    await dashboard.entry('color', 'None').pick.click();
    const plain = state.replace('col=source', 'col=none');
    await expect.poll(() => stateOf(page)).toBe(`${plain}&${zoom}`);
    await expect(dashboard.inViewWords).toHaveText(/ · 10 of 20 days \(zoomed\)$/);
    await expect(dashboard.undoZoom).toHaveCount(1);

    await dashboard.grain('Week').click();
    await expect(dashboard.seriesCaption).toHaveText('Quota week');
    expect(await stateOf(page)).toBe(plain.replace('time,day', 'time,qweek'));
    await expect(dashboard.inViewWords).toHaveText(/^Week \d+ → Week \d+ · 4 weeks$/);
    await expect(dashboard.undoZoom).toHaveCount(0);

    await page.goBack();
    await expect(dashboard.inViewWords).toHaveText(/ · 10 of 20 days \(zoomed\)$/);

    await dashboard.time.click();
    await dashboard.ranges.filter({ hasText: /^Last 4 quota weeks$/ }).click();
    await expect.poll(() => stateOf(page)).not.toContain('z=');
    await expect(dashboard.inViewWords).not.toHaveText(/zoomed/);

    await page.goBack();
    await expect(dashboard.inViewWords).toHaveText(/zoomed/);
    await dashboard.quickFilter('Cache misses').toggle.click();
    await expect.poll(() => stateOf(page)).toBe(plain.replace('&col', '&b=misses&col'));
  });

  test('stands in its place on the axis as the walk’s event brings more to it, the address as it was; a gesture under way is left alone, the new figures drawn as it ends', { tag: '@live' }, async ({ page, people, projects, collection, shell, dashboard, hearing }) => {
    await setDesktopViewport(page, TALL);
    const { four, more } = await load(people, projects, collection, 'tally');
    await open(shell, dashboard, `t=all&by=pturn&p=order&m=calls.count&${four}&col=none`, 1);
    await hearing.settled(COLLECTION);
    await dashboard.windowTool('in').click();
    await expect(dashboard.undoZoom).toHaveCount(1);
    const zoomed = await stateOf(page);
    // Its first turn and how many it holds: the other projects' turns come at the same times.
    const inView = async () => /^(.+) → .+ · (\d+) of /.exec((await dashboard.inViewWords.textContent())!)!.slice(1);
    const [first, held] = await inView();
    const [from, to] = [await placeOn(dashboard, 0.5, Number(held)), await placeOn(dashboard, 1.5, Number(held))];
    await page.mouse.move(...from);
    await page.mouse.down();
    await page.mouse.move(...to, { steps: 3 });
    const brush = await box(dashboard.brush);
    const kept = () => dashboard.series.evaluate((plot) => plot.querySelectorAll('.kept').length);
    await dashboard.series.evaluate((plot) => plot.querySelectorAll('.dot, .column').forEach((mark) => mark.classList.add('kept')));
    const marks = await kept();
    expect(marks).toBeGreaterThan(0);

    await more();
    const heard = waitForSseEvent(page, { streamId: 'collection_changed', phase: 'message', event: 'collection_changed' });
    expect((await collection.walk()).announced).toBe(true);
    await heard;

    // The figures of the headings have come; the plot and the brush are as they were.
    await expect(dashboard.seriesSaid).toContainText(`All ${2 * TALLY.calls}`);
    expect(await kept()).toBe(marks);
    expect(await box(dashboard.brush)).toEqual(brush);

    // Back where it began, it leaves the window as it was, and the plot has the new figures.
    await page.mouse.move(...from, { steps: 3 });
    await page.mouse.up();
    await expect.poll(kept).toBe(0);

    await expect(dashboard.inViewWords).toHaveText(new RegExp(` of ${2 * TALLY.turns} Pilot turns \\(zoomed\\)$`));
    expect(await inView()).toEqual([first, String(2 * Number(held))]);
    expect(await stateOf(page)).toBe(zoomed);
    await expect(dashboard.undoZoom).toHaveCount(1);
  });
});
