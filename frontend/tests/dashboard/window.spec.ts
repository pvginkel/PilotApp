/**
 * A series zooms and pans on a line (F164.5), over time by the week or the day and in order: a drag
 * over the plot zooms to what it takes in, under a brush with a panel of its own, and drills nowhere; a
 * right-button drag pans; Ctrl or Cmd with the wheel zooms about the pointer and Shift with it pans; a
 * right click that does not drag does nothing. A gesture holds its window outside React (F164.1): the
 * plot and the words of what is in view follow it by hand, and the state and the address take it once,
 * as it ends, in place of the entry. The window is a slice of what was loaded: it asks nothing, and the
 * scale fits it. The tools in the card's bar pan, zoom, fit and undo. The window goes with the place it
 * lies in; the walk's event leaves it, and a gesture under way, alone (F160.6); a reload brings it back
 * with no Undo (F160.10). The rules' own spec is `window-rules.spec.ts`. The figures are the weeks' and
 * the tally's, on projects of the spec's own.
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
  return { project: ids[0], chip: chipOf(ids.slice(0, 2)), four: chipOf(ids), more: () => collection.loadScenario('tally', { 'recipe-box': ids[2], 'bike-log': ids[3] }) };
}

async function answered(page: Page, backendUrl: string, state: string): Promise<Series> {
  const response = await page.request.get(`${backendUrl}/api/dashboard/series`, { params: { state } });
  expect(response.status(), await response.text()).toBe(200);
  return (await response.json()) as Series;
}

/** The state the address names, its tab's id read off. */
const stateOf = (page: Page) => decodeURIComponent(new URL(page.url()).hash.replace(/^#dash\/[^/=]+\//, ''));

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
  drawn: string[];
}

/**
 * What the page does from the call on, read by the answer: the addresses it writes, by a new entry or in
 * place of one, how often it changes the card but for the plot, the panel by the pointer and the words
 * of what is in view, which a gesture draws by hand, and those words each time they change, after how
 * many addresses it had written by then.
 */
async function watch(page: Page): Promise<() => Promise<Seen>> {
  await page.evaluate(() => {
    const seen: Seen = { addresses: [], changes: 0, drawn: [] };
    Object.assign(window, { seen });
    for (const move of ['pushState', 'replaceState'] as const) {
      const own = history[move].bind(history);
      history[move] = (state, unused, url) => {
        if (url != null) seen.addresses.push(`${move} ${String(url).split('&').at(-1)}`);
        own(state, unused, url);
      };
    }
    const byHand = ['dashboard.series', 'dashboard.tip', 'dashboard.window.words'].map((id) => `[data-testid="${id}"]`).join(', ');
    new MutationObserver((records) => {
      seen.changes += records.filter(({ target }) => !(target instanceof Element && target.closest(byHand) !== null)).length;
    }).observe(document.querySelector('[data-testid="dashboard.card"]')!, { subtree: true, childList: true, attributes: true, characterData: true });
    const words = document.querySelector('[data-testid="dashboard.window.words"]');
    if (words !== null) new MutationObserver(() => seen.drawn.push(`${seen.addresses.length}: ${words.textContent}`)).observe(words, { childList: true });
  });
  return () => page.evaluate(() => (window as unknown as { seen: Seen }).seen);
}

/** The weeks by the day, two projects of theirs under one chip, their cost over the median cost of a turn. */
async function byDay(page: Page, backendUrl: string, { people, projects, collection }: { people: People; projects: Projects; collection: Collection }) {
  const { project, chip, ...more } = await load(people, projects, collection, 'weeks');
  const state = `t=all&by=project&p=time,day&m=cost.sum&m=cost.median.pturn&${chip}&col=source`;
  const answer = await answered(page, backendUrl, state);
  expect(answer.points).toHaveLength(DAYS);
  return { project, chip, state, answer, ...more };
}

/** The view `state` open and standing where it stays. */
async function open(shell: { open: (to: string) => Promise<unknown> }, dashboard: DashboardPage, project: string, state: string, panels = 2) {
  await shell.open(`${projectAddress(project)}${dashboardAddress(state)}`);
  await dashboard.settled();
  await expect(dashboard.seriesPanels).toHaveCount(panels);
}

const name = /(Mon|Tue|Wed|Thu|Fri|Sat|Sun) \d{1,2} [A-Z][a-z]{2}( \d{4})?/.source;

test.describe('A drag over the plot', () => {
  test('zooms to the days under its brush, written once as it ends, in place of the entry; it asks nothing, its scale fits what is in view, and its release drills nowhere', { tag: '@core' }, async ({
    page,
    backendUrl,
    people,
    projects,
    collection,
    shell,
    dashboard,
  }) => {
    await setDesktopViewport(page, TALL);
    const { project, state, answer } = await byDay(page, backendUrl, { people, projects, collection });
    await open(shell, dashboard, project, state);
    await expect(dashboard.inViewWords).toHaveText(new RegExp(`^${name} → ${name} · 20 days$`));
    const reads = dashboard.dashboardReads();
    const seen = await watch(page);
    const entries = await page.evaluate(() => history.length);
    const surface = await box(dashboard.seriesSurface);
    const cost = dashboard.seriesPanel(0);

    await page.mouse.move(...(await placeOn(dashboard, 4.4, DAYS)));
    await page.mouse.down();
    await page.mouse.move(...(await placeOn(dashboard, 9.6, DAYS)), { steps: 5 });

    const brush = await box(dashboard.brush);
    expect(brush.x).toBeCloseTo(surface.x + (4 * surface.width) / DAYS, 0);
    expect(brush.width).toBeCloseTo((6 * surface.width) / DAYS, 0);
    await expect(dashboard.tipHeads).toHaveText([new RegExp(`^Zoom into ${name} → ${name}$`)]);
    expect(await dashboard.tipLines()).toEqual(['6 of the 20 days in view']);
    await expect(dashboard.cross).toHaveCount(0);
    expect(await seen()).toMatchObject({ addresses: [], changes: 0 });

    await page.mouse.up();

    await expect(dashboard.inViewWords).toHaveText(new RegExp(`^${name} → ${name} · 6 of 20 days \\(zoomed\\)$`));
    await expect(dashboard.brush).toHaveCount(0);
    await expect(dashboard.tip).toBeHidden();
    const zoomed = windowOf(answer, 4, 9);
    expect((await seen()).addresses).toEqual([`replaceState ${zoomed}`]);
    expect(stateOf(page)).toBe(`${state}&${zoomed}`);
    expect(await page.evaluate(() => history.length)).toBe(entries);
    const largest = Math.max(...answer.points.slice(4, 10).map((point) => point.values[0]!));
    expect(largest).toBeLessThan(Math.max(...answer.points.map((point) => point.values[0]!)));
    await expect(cost.scale.last()).toHaveText(figure('usd', largest));
    expect(await cost.columns.evaluateAll((paths) => paths.map((path) => path.getAttribute('d')!.split('M').length - 1))).toEqual(
      answer.color!.values.map((_, source) => answer.points.slice(4, 10).filter((point) => point.split![0]![source] > 0).length),
    );

    // Under the pointer stands the day in view, and a click there drills into it, its window gone with the place it leaves.
    await page.mouse.move(...(await placeOn(dashboard, 1.5, 6)));
    expect((await dashboard.tipLines())[0]).toContain(`Cost: ${figure('usd', answer.points[5].values[0])}`);
    expect(reads()).toEqual([]);
    await page.mouse.click(...(await placeOn(dashboard, 1.5, 6)));
    await expect(dashboard.seriesCaption).toHaveText('Hour of day');
    const day = String(answer.points[5].key);
    expect(stateOf(page)).toBe(state.replace('t=all', `t=c,${day},${day}`).replace('time,day', 'time,hod'));
    await expect(dashboard.windowTools).toHaveCount(0);
  });

  test('back where it began, or up and down, zooms nowhere and drills nowhere', async ({ page, backendUrl, people, projects, collection, shell, dashboard }) => {
    await setDesktopViewport(page, TALL);
    const { project, state } = await byDay(page, backendUrl, { people, projects, collection });
    await open(shell, dashboard, project, state);
    const seen = await watch(page);
    const [x, y] = await placeOn(dashboard, 4.5, DAYS);

    await page.mouse.move(x, y);
    await page.mouse.down();
    await page.mouse.move(x + 200, y, { steps: 3 });
    await expect(dashboard.brush).toHaveCount(1);
    await page.mouse.move(x + 2, y, { steps: 3 });
    await expect(dashboard.brush).toHaveCount(0);
    await page.mouse.up();
    await page.mouse.down();
    await page.mouse.move(x + 2, y + 60, { steps: 3 });
    await page.mouse.up();

    // A click after them drills: what they did has had its time.
    await page.mouse.click(x, y);
    await expect(dashboard.seriesCaption).toHaveText('Hour of day');
    expect((await seen()).addresses).toHaveLength(1);
  });

  test('on a weekday’s axis, whose values come round again, does nothing: no brush, no window, no drill, and the bar has no tools', async ({ page, people, projects, collection, shell, dashboard }) => {
    await setDesktopViewport(page, TALL);
    const { project, chip } = await load(people, projects, collection, 'weeks');
    await open(shell, dashboard, project, `t=all&by=project&p=time,weekday&m=cost.sum&${chip}&col=none`, 1);
    await expect(dashboard.windowTools).toHaveCount(0);
    const seen = await watch(page);

    await page.mouse.move(...(await placeOn(dashboard, 0.5, 5)));
    await page.mouse.down();
    await page.mouse.move(...(await placeOn(dashboard, 2.5, 5)), { steps: 3 });
    await expect(dashboard.brush).toHaveCount(0);
    await page.mouse.up();

    await expect(dashboard.seriesCaption).toHaveText('Weekday');
    expect((await seen()).addresses).toEqual([]);
    await page.mouse.click(...(await placeOn(dashboard, 2.5, 5)));
    await expect(dashboard.rows).not.toHaveCount(0);
    expect((await seen()).addresses).toHaveLength(1);
  });

  for (const size of [0, 4]) {
    test(`has its brush under the pointer at the UI size ${Math.round(((29 + size) / 30) * 100)} %`, async ({ page, backendUrl, people, projects, collection, shell, dashboard }) => {
      await setDesktopViewport(page, TALL);
      const { project, state, answer } = await byDay(page, backendUrl, { people, projects, collection });
      await page.addInitScript((step) => localStorage.setItem('pilot', JSON.stringify({ size: step })), size);
      await open(shell, dashboard, project, state);
      const surface = await box(dashboard.seriesSurface);

      // At either end of a day's place, where a measure left zoomed reads the day beside it.
      await page.mouse.move(...(await placeOn(dashboard, 14.06, DAYS)));
      await page.mouse.down();
      const [x, y] = await placeOn(dashboard, 17.94, DAYS);
      await page.mouse.move(x, y, { steps: 5 });

      const brush = await box(dashboard.brush);
      expect(brush.x).toBeCloseTo(surface.x + (14 * surface.width) / DAYS, 0);
      expect(brush.x + brush.width).toBeCloseTo(surface.x + (18 * surface.width) / DAYS, 0);
      expect((await box(dashboard.tip)).y - y).toBeCloseTo((14 * (29 + size)) / 30, 0);
      await page.mouse.up();
      await expect.poll(() => stateOf(page)).toBe(`${state}&${windowOf(answer, 14, 17)}`);
    });
  }
});

test.describe('A right-button drag', () => {
  test('pans: the plot and the words of what is in view follow it by hand, nothing rendered and nothing written, and as it ends the window is written once; a right click that does not drag does nothing', async ({
    page,
    backendUrl,
    people,
    projects,
    collection,
    shell,
    dashboard,
  }) => {
    await setDesktopViewport(page, TALL);
    const { project, state, answer } = await byDay(page, backendUrl, { people, projects, collection });
    const zoomed = `${state}&${windowOf(answer, 2, 5)}`;
    await open(shell, dashboard, project, zoomed);
    const words = await dashboard.inViewWords.textContent();
    const names = await dashboard.seriesNames.allTextContents();
    expect(names).toHaveLength(4);
    const menus = await page.evaluateHandle(() => {
      const opened: boolean[] = [];
      window.addEventListener('contextmenu', (event) => opened.push(event.defaultPrevented));
      return opened;
    });
    const reads = dashboard.dashboardReads();
    const seen = await watch(page);

    await page.mouse.click(...(await placeOn(dashboard, 1.5, 4)), { button: 'right' });
    expect(await seen()).toMatchObject({ addresses: [], changes: 0 });

    await page.mouse.move(...(await placeOn(dashboard, 0.25, 4)));
    await page.mouse.down({ button: 'right' });
    await page.mouse.move(...(await placeOn(dashboard, 1.25, 4)), { steps: 6 });

    // A day earlier, the first name one place on.
    await expect(dashboard.seriesNames.nth(1)).toHaveText(names[0]);
    await expect(dashboard.inViewWords).not.toHaveText(words!);
    await expect(dashboard.tip).toBeHidden();
    // Past the start of the axis it stops there, the drag still measured from where it began.
    await page.mouse.move(...(await placeOn(dashboard, 3.75, 4)), { steps: 3 });
    await expect(dashboard.seriesNames.nth(2)).toHaveText(names[0]);
    expect(await seen()).toMatchObject({ addresses: [], changes: 0 });
    expect(stateOf(page)).toBe(zoomed);
    await page.mouse.move(...(await placeOn(dashboard, 1.25, 4)), { steps: 3 });
    await page.mouse.up({ button: 'right' });

    await expect.poll(() => stateOf(page)).toBe(`${state}&${windowOf(answer, 1, 4)}`);
    await expect(dashboard.inViewWords).toHaveText(/ · 4 of 20 days \(zoomed\)$/);
    expect((await seen()).addresses).toEqual([`replaceState ${windowOf(answer, 1, 4)}`]);
    expect(reads()).toEqual([]);
    expect(await menus.evaluate((opened) => [opened.length > 0, opened.every(Boolean)])).toEqual([true, true]);
    // A pan is no step for Undo.
    await expect(dashboard.undoZoom).toHaveCount(0);
  });
});

test.describe('The wheel', () => {
  test('with Ctrl zooms about the pointer and with Shift pans, each turn of it written once it rests; alone it scrolls the page', async ({ page, backendUrl, people, projects, collection, shell, dashboard }) => {
    await setDesktopViewport(page, { width: 1500, height: 700 });
    const { project, state, answer } = await byDay(page, backendUrl, { people, projects, collection });
    await open(shell, dashboard, project, state);
    const reads = dashboard.dashboardReads();
    const seen = await watch(page);
    const [x, y] = await placeOn(dashboard, 5.5, DAYS);
    await page.mouse.move(x, y);
    const under = () => dashboard.tipHeads.first().textContent();
    const day = await under();

    await page.keyboard.down('Control');
    await Promise.all([1, 2, 3].map(() => page.mouse.wheel(0, -100)));

    // Drawn before anything is written, the day under the pointer still under it, and the crosshair on it.
    await expect(dashboard.inViewWords).toHaveText(/ · 6 of 20 days \(zoomed\)$/);
    expect((await seen()).drawn.at(-1)).toMatch(/^0: .+ · 6 of 20 days \(zoomed\)$/);
    expect(await under()).toBe(day);
    await expect(dashboard.cross).toHaveCount(1);
    await page.keyboard.up('Control');
    await expect.poll(() => stateOf(page)).toBe(`${state}&${windowOf(answer, 4, 9)}`);
    expect((await seen()).addresses).toHaveLength(1);

    await page.keyboard.down('Shift');
    await page.mouse.wheel(0, 500);
    await page.keyboard.up('Shift');
    await expect.poll(() => stateOf(page)).not.toBe(`${state}&${windowOf(answer, 4, 9)}`);
    await expect(dashboard.inViewWords).toHaveText(/ · 6 of 20 days \(zoomed\)$/);
    expect((await seen()).drawn.at(-1)).toMatch(/^1: /);
    expect((await seen()).addresses).toHaveLength(2);
    expect(await dashboard.scrollTop()).toBe(0);
    expect(reads()).toEqual([]);

    await page.mouse.wheel(0, 100);
    await expect.poll(() => dashboard.scrollTop()).toBeGreaterThan(0);
    expect((await seen()).addresses).toHaveLength(2);
  });

  test('ends its turn at the next press, which finds its window written: Undo beside it goes back over it at once', async ({ page, backendUrl, people, projects, collection, shell, dashboard }) => {
    await setDesktopViewport(page, TALL);
    const { project, state, answer } = await byDay(page, backendUrl, { people, projects, collection });
    await open(shell, dashboard, project, state);
    await page.mouse.move(...(await placeOn(dashboard, 5.5, DAYS)));
    const seen = await watch(page);
    await page.keyboard.down('Control');
    await page.mouse.wheel(0, -200);
    await page.keyboard.up('Control');
    await expect(dashboard.inViewWords).toHaveText(/ of 20 days \(zoomed\)$/);

    // A zoom from the wheel's window by the tools, at once.
    await dashboard.windowTool('in').click();

    // Half of the wheel's nine days.
    await expect(dashboard.inViewWords).toHaveText(/ · 4 of 20 days \(zoomed\)$/);
    await expect(dashboard.undoZoom).toHaveAttribute('title', /\(2 steps\)/);
    await dashboard.undoZoom.click();
    await dashboard.undoZoom.click();
    await expect.poll(() => stateOf(page)).toBe(state);
    expect((await seen()).addresses).toHaveLength(4);
    expect(answer.points).toHaveLength(DAYS);
  });
});

test.describe('The tools in the card’s bar', () => {
  test('stand after the presentation: they pan by half of what is in view, zoom by two and fit the whole axis; Undo goes back over each zoom to its exact window, a pan being none', async ({
    page,
    backendUrl,
    people,
    projects,
    collection,
    shell,
    dashboard,
  }) => {
    await setDesktopViewport(page, TALL);
    const { project, state, answer } = await byDay(page, backendUrl, { people, projects, collection });
    await open(shell, dashboard, project, state);
    expect(await dashboard.cardHead.locator('> *').evaluateAll((parts) => parts.map((part) => part.getAttribute('data-testid') ?? (part.classList.contains('end') ? 'end' : 'left')))).toEqual(['left', 'dashboard.window', 'end']);
    await expect(dashboard.undoZoom).toHaveCount(0);
    expect(await dashboard.inViewWords.getAttribute('title')).toBe(await dashboard.inViewWords.textContent());
    const reads = dashboard.dashboardReads();
    const at = (first: number, last: number) => expect.poll(() => stateOf(page)).toBe(`${state}&${windowOf(answer, first, last)}`);

    // The whole axis pans nowhere.
    await dashboard.windowTool('right').click();
    expect(stateOf(page)).toBe(state);

    await dashboard.windowTool('in').click();
    await at(5, 14);
    await dashboard.windowTool('right').click();
    await at(10, 19);
    await dashboard.windowTool('in').click();
    await dashboard.windowTool('left').click();
    await at(10, 14);
    await dashboard.windowTool('fit').click();
    await expect.poll(() => stateOf(page)).toBe(state);
    await expect(dashboard.windowTool('fit')).toHaveAttribute('title', 'Fit: The whole axis');

    await dashboard.undoZoom.click();
    await at(10, 14);
    await dashboard.undoZoom.click();
    await at(10, 19);
    await expect(dashboard.undoZoom).toHaveAttribute('title', /\(1 step\)/);
    await dashboard.undoZoom.click();
    await expect.poll(() => stateOf(page)).toBe(state);
    await expect(dashboard.undoZoom).toHaveCount(0);
    expect(reads()).toEqual([]);
  });

  test('zoom a series in order, its points in view with their items and its time axis', async ({ page, backendUrl, people, projects, collection, shell, dashboard }) => {
    await setDesktopViewport(page, TALL);
    const { project, chip } = await load(people, projects, collection, 'weeks');
    const state = `t=all&by=pturn&p=order&m=cost.sum&${chip}&col=none`;
    await open(shell, dashboard, project, state, 1);
    const { points } = await answered(page, backendUrl, state);
    await expect(dashboard.inViewWords).toHaveText(/ · 204 Pilot turns$/);

    await dashboard.windowTool('in').click();

    await expect(dashboard.inViewWords).toHaveText(/ · 102 of 204 Pilot turns \(zoomed\)$/);
    await page.mouse.move(...(await placeOn(dashboard, 0.5, 102)));
    await expect(dashboard.tipHeads.first()).toHaveText(points[51].label!);
    expect((await dashboard.tipLines())[1]).toContain(`Cost: ${figure('usd', points[51].values[0])}`);
  });
});

test.describe('The window', () => {
  test('stays with the tab: another tab and back brings it with its Undo, a reload brings it with none; a tab closed and opened again by Back has none', async ({ page, backendUrl, people, projects, collection, shell, dashboard }) => {
    await setDesktopViewport(page, TALL);
    const { project, state, answer } = await byDay(page, backendUrl, { people, projects, collection });
    await open(shell, dashboard, project, state);
    await dashboard.windowTool('in').click();
    await expect(dashboard.undoZoom).toHaveCount(1);
    const zoomed = `${state}&${windowOf(answer, 5, 14)}`;

    await dashboard.newView.click();
    await expect(dashboard.panel).toBeVisible();
    await dashboard.lineTabs.first().click();
    await expect(dashboard.undoZoom).toHaveCount(1);
    expect(stateOf(page)).toBe(zoomed);

    await dashboard.lineTabs.first().getByTestId('dashboard.tabs.tab.close').click();
    await expect(dashboard.panel).toBeVisible();
    await page.goBack();
    await page.goBack();
    await expect(dashboard.inViewWords).toHaveText(/ · 10 of 20 days \(zoomed\)$/);
    await expect(dashboard.undoZoom).toHaveCount(0);

    await dashboard.windowTool('in').click();
    await expect(dashboard.undoZoom).toHaveCount(1);
    const left = stateOf(page);
    await page.reload();
    await expect(dashboard.inViewWords).toHaveText(/ of 20 days \(zoomed\)$/);
    expect(stateOf(page)).toBe(left);
    await expect(dashboard.undoZoom).toHaveCount(0);
  });

  test('goes with the place it lies in, at a new time, chip or grain, and stays at a new color or measure; Back brings it again', async ({ page, backendUrl, people, projects, collection, shell, dashboard }) => {
    await setDesktopViewport(page, TALL);
    const { project, state, answer } = await byDay(page, backendUrl, { people, projects, collection });
    await open(shell, dashboard, project, state);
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
    expect(stateOf(page)).toBe(plain.replace('time,day', 'time,qweek'));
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

  test('and a gesture under way are left alone by the walk’s event: the new figures are drawn as it ends', async ({ page, people, projects, collection, shell, dashboard, deploymentSse }) => {
    await setDesktopViewport(page, TALL);
    const { project, four, more } = await load(people, projects, collection, 'tally');
    await open(shell, dashboard, project, `t=all&by=pturn&p=order&m=calls.count&${four}&col=none`, 1);
    await deploymentSse.ensureConnected();
    await expect(dashboard.inViewWords).toHaveText(new RegExp(` · ${TALLY.turns} Pilot turns$`));
    const kept = () => dashboard.series.evaluate((plot) => plot.querySelectorAll('.kept').length);
    await page.mouse.move(...(await placeOn(dashboard, 1.5, TALLY.turns)));
    await page.mouse.down();
    await page.mouse.move(...(await placeOn(dashboard, 2.5, TALLY.turns)), { steps: 3 });
    const [brush, tip] = [await box(dashboard.brush), await dashboard.tipLines()];
    await dashboard.series.evaluate((plot) => plot.querySelectorAll('.dot, .column').forEach((mark) => mark.classList.add('kept')));
    const marks = await kept();
    expect(marks).toBeGreaterThan(0);
    const read = page.waitForResponse((response) => new URL(response.url()).pathname === '/api/dashboard/series');

    await more();
    const heard = waitForSseEvent(page, { streamId: 'collection_changed', phase: 'message', event: 'collection_changed' });
    expect((await collection.walk()).announced).toBe(true);
    await heard;
    await read;

    // The figures of the headings have come; the plot, the brush and its panel are as they were.
    await expect(dashboard.seriesSaid).toContainText(`All ${2 * TALLY.calls}`);
    expect(await kept()).toBe(marks);
    expect(await box(dashboard.brush)).toEqual(brush);
    expect(await dashboard.tipLines()).toEqual(tip);

    // Back where it began, it leaves the window as it was, and the plot has the new figures.
    const state = stateOf(page);
    await page.mouse.move(...(await placeOn(dashboard, 1.5, TALLY.turns)), { steps: 3 });
    await page.mouse.up();
    await expect(dashboard.inViewWords).toHaveText(new RegExp(` · ${2 * TALLY.turns} Pilot turns$`));
    expect(await kept()).toBe(0);
    expect(stateOf(page)).toBe(state);
  });

  test('stands in its place on the axis as the walk’s event brings more to it, the address as it was', async ({ page, people, projects, collection, shell, dashboard, deploymentSse }) => {
    await setDesktopViewport(page, TALL);
    const { project, four, more } = await load(people, projects, collection, 'tally');
    await open(shell, dashboard, project, `t=all&by=pturn&p=order&m=calls.count&${four}&col=none`, 1);
    await deploymentSse.ensureConnected();
    await dashboard.windowTool('in').click();
    await expect(dashboard.undoZoom).toHaveCount(1);
    const zoomed = stateOf(page);
    // Its first turn and how many it holds: the other projects' turns come at the same times.
    const inView = async () => /^(.+) → .+ · (\d+) of /.exec((await dashboard.inViewWords.textContent())!)!.slice(1);
    const [first, held] = await inView();

    await more();
    expect((await collection.walk()).announced).toBe(true);

    await expect(dashboard.inViewWords).toHaveText(new RegExp(` of ${2 * TALLY.turns} Pilot turns \\(zoomed\\)$`));
    expect(await inView()).toEqual([first, String(2 * Number(held))]);
    expect(stateOf(page)).toBe(zoomed);
    await expect(dashboard.undoZoom).toHaveCount(1);
  });
});
