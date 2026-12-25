/**
 * A view in order and over time (F163.3, F164.1): the presentation's control offers In order where the
 * By has an order and Over time with its grain beside it, each pick a new entry; the view is then a
 * series, a panel per measure over one axis, a sum's columns stacked by the color and any other
 * measure's dots joined by a line over time, the running quota week hatched, what lies off the axis
 * said, and past the points answered a line saying how many there are. It draws what its state names of
 * the items' dots, the outliers' rings, the band and the medians (F164.2), each panel saying what it
 * draws beside its title, Relative reading it in multiples of its median. Its plot is painted by hand
 * into a node the page renders empty, at the card's width, down to 320 px. A panel's title is its
 * measure's heading, which sorts nothing and is dragged down the chart. The series is a query of its
 * own, asked with no rows, keyed without the look, read again on the walk's event and held by a tab
 * out of sight (F160.6). The geometry's own spec is `series-rules.spec.ts`. The figures are the
 * tally's (`TALLY`), beside the weeks' where a view spans several, on two projects of the spec's own.
 */

import type { Locator, Page } from '@playwright/test';
import type { components } from '@/lib/api/generated/types';
import { figure, multiple } from '@/lib/dashboard/figures';
import { test, expect } from '../support/fixtures';
import { TALLY, type Collection } from '../support/collection';
import { makeUnique } from '../support/helpers';
import { waitForSseEvent } from '../support/helpers/test-events';
import { PageFetches, slowNetwork } from '../support/network';
import { dashboardAddress } from '../support/page-objects/dashboard-page';
import type { People } from '../support/people';
import { projectAddress, type Projects } from '../support/projects';
import { setDesktopViewport } from '../support/screen';

type Series = components['schemas']['SeriesResponseSchema.7edbcdf'];

/** The scenarios loaded on two projects of the person's, one after the other, the chip that keeps them, and the tally's load on two more under the chip that keeps all four. */
async function load(people: People, projects: Projects, collection: Collection, ...scenarios: ('tally' | 'weeks')[]) {
  const me = await people.signIn();
  const ids: string[] = [];
  for (const name of ['Recipes', 'Bikes', 'Pantry', 'Rides']) ids.push(await projects.make({ name: makeUnique(name), members: [me.handle!] }));
  for (const scenario of scenarios) await collection.loadScenario(scenario, { 'recipe-box': ids[0], 'bike-log': ids[1] });
  const chipOf = (kept: string[]) => `c=project:${[...kept].sort().join(',')}`;
  return {
    project: ids[0],
    chip: chipOf(ids.slice(0, 2)),
    four: chipOf(ids),
    more: () => collection.loadScenario('tally', { 'recipe-box': ids[2], 'bike-log': ids[3] }),
  };
}

const historyLength = (page: Page) => page.evaluate(() => history.length);

/** The state the address names, its tab's id read off. */
const stateOf = (page: Page) => decodeURIComponent(new URL(page.url()).hash.replace(/^#dash\/[^/=]+\//, ''));

/** A window that holds the three panels of a series whole. */
const TALL = { width: 1280, height: 1100 };

const pressed = (buttons: Locator) => buttons.evaluateAll((all) => all.filter((button) => button.getAttribute('aria-pressed') === 'true').map((button) => button.textContent));

/** How many columns, or dots, the paths of `marks` draw, each from its own `M`. */
const drawn = (marks: Locator) => marks.evaluateAll((paths) => paths.map((path) => path.getAttribute('d')!.split('M').length - 1));

const box = async (locator: Locator) => (await locator.boundingBox())!;

/** The series of `state` as the server answers it. */
async function answered(page: Page, backendUrl: string, state: string): Promise<Series> {
  const response = await page.request.get(`${backendUrl}/api/dashboard/series`, { params: { state } });
  expect(response.status(), await response.text()).toBe(200);
  return (await response.json()) as Series;
}

test.describe('A view over time', () => {
  test('is what Pilot’s own Where the week went opens as: the cost and the overhead by the week, colored by source, its series asked and no rows', { tag: '@core' }, async ({
    people,
    projects,
    shell,
    dashboard,
  }) => {
    const me = await people.signIn();
    const project = await projects.make({ name: makeUnique('Recipes'), members: [me.handle!] });
    const [series, rows] = [dashboard.seriesReads(), dashboard.rowsReads()];
    await shell.open(`${projectAddress(project)}#dash`);
    await dashboard.view(dashboard.systemViews, 'Where the week went').getByTestId('dashboard.panel.view.open').click();

    await expect(dashboard.series).toBeVisible();
    await expect(dashboard.seriesPanels).toHaveCount(2);
    await expect(dashboard.measureHeadings).toHaveText(['Cost', 'Overhead ratio']);
    await expect(dashboard.seriesCaption).toHaveText('Quota week');
    await expect(dashboard.legend.locator('.lbl')).toHaveText('Source, by Cost');
    await expect(dashboard.legendValues).not.toHaveCount(0);
    expect(await pressed(dashboard.presentation)).toEqual(['Over time']);
    expect(await pressed(dashboard.grains)).toEqual(['Week']);
    await expect(dashboard.rows).toHaveCount(0);
    // Under the dev server's StrictMode a first read is cancelled as its mount is undone, and sent again.
    expect([...new Set(series())]).toEqual(['t=l8&by=project&p=time,qweek&m=cost.sum&m=r:overhead&col=source']);
    expect(rows()).toEqual([]);
  });

  test('draws a panel a measure over the weeks it spans: a count’s columns stacked by the color, a ratio’s dots joined by a line, each on its own scale, the running week hatched', async ({
    page,
    backendUrl,
    people,
    projects,
    collection,
    shell,
    dashboard,
  }) => {
    // The weeks end with the last that is over; the tally, loaded beside them, stands in the running one.
    const { project, chip } = await load(people, projects, collection, 'weeks', 'tally');
    const state = `t=all&by=project&p=time,qweek&m=calls.count&m=r:overhead&${chip}&col=source`;
    await shell.open(`${projectAddress(project)}${dashboardAddress(state)}`);

    await expect(dashboard.seriesPanels).toHaveCount(2);
    const answer = await answered(page, backendUrl, state);
    const weeks = answer.points.length;
    expect(weeks).toBeGreaterThanOrEqual(5);
    // The browser writes a day the American way: the month first. A week another spec's usage reading cut short may have no number.
    await expect(dashboard.seriesNames).toHaveText(Array(weeks).fill(/^Week (\d{1,2} ·|of) \d{1,2}\/\d{1,2}$/));

    const calls = dashboard.seriesPanel(0);
    const largest = Math.max(...answer.points.map((point) => point.values[0]!));
    await expect(calls.scale).toHaveText(['0', String(Math.round(largest / 2)), String(largest)]);
    // A path a source, with a column in each week that holds Calls of it.
    expect(await drawn(calls.columns)).toEqual(answer.color!.values.map((_, source) => answer.points.filter((point) => point.split![0]![source] > 0).length));
    const fills = (marks: Locator) => marks.evaluateAll((paths) => paths.map((path) => (path as SVGPathElement).style.fill));
    expect(await fills(calls.columns)).toEqual(answer.color!.values.map((_, source) => `var(--series-${source})`));
    await expect(calls.dots).toHaveCount(0);

    const overhead = dashboard.seriesPanel(1);
    await expect(overhead.columns).toHaveCount(0);
    await expect(overhead.line).toHaveCount(1);
    // A dot a week that has the ratio, in the hue of the source that cost the most in it.
    const dots = answer.points.filter((point) => point.values[1] !== null).map((point) => point.color!);
    const sources = [...new Set(dots)].sort();
    expect(await drawn(overhead.dots)).toEqual(sources.map((source) => dots.filter((each) => each === source).length));
    expect(await fills(overhead.dots)).toEqual(sources.map((source) => `var(--series-${source})`));

    await expect(dashboard.runningWords).toHaveText(/^Week .+ · \d{1,3}% elapsed$/);
    const plot = await box(dashboard.series);
    const hatched = await box(dashboard.runningWeek);
    // The last of the weeks, to the plot's right end.
    expect(hatched.width).toBeCloseTo((plot.width - 92) / weeks, 0);
    expect(hatched.x + hatched.width).toBeCloseTo(plot.x + plot.width - 18, 0);
  });

  test('says what lies off its axis, and of a scope with nothing in it that there is nothing, its headings kept', async ({ page, people, projects, collection, shell, dashboard }) => {
    const { project, chip } = await load(people, projects, collection, 'tally');
    // The seed's history holds conversations no Pilot session ran.
    const read = page.waitForResponse((response) => new URL(response.url()).pathname === '/api/dashboard/series' && response.ok());
    await shell.open(`${projectAddress(project)}${dashboardAddress('t=all&by=psession&p=order&m=calls.count')}`);
    const { off_axis: off } = (await (await read).json()) as Series;
    await expect(dashboard.offAxis).toHaveText(`Off the axis: (No Pilot session), ${off!.values[0]!.toLocaleString('en-US')}`);

    await dashboard.go(dashboardAddress(`t=all&by=project&p=time,day&m=cost.sum&m=calls.count&${chip}&c=effort:none`));

    await expect(dashboard.empty).toHaveText('Nothing in this scope');
    await expect(dashboard.measureHeadings).toHaveText(['Cost', 'Calls']);
    await expect(dashboard.series).toHaveCount(0);
    await expect(dashboard.offAxis).toHaveCount(0);
  });
});

test.describe('The presentation’s control', () => {
  test('turns the view over time, by the week, then by the grain picked, each a new entry, By dimmed; and back to rows in the sort they had', async ({
    page,
    people,
    projects,
    collection,
    shell,
    dashboard,
  }) => {
    const { project, chip } = await load(people, projects, collection, 'tally');
    await shell.open(`${projectAddress(project)}${dashboardAddress(`t=all&by=project&m=cost.sum&m=calls.count&${chip}&col=none`)}`);
    await expect(dashboard.presentation).toHaveText(['Rows', 'Over time', 'Table']);
    await expect(dashboard.grains).toHaveCount(0);
    // By Calls, the largest first, the recipes; by default the bikes, the most cost.
    await dashboard.measure('Calls').sort.click();
    await expect(dashboard.labels.first()).toHaveText(/^Recipes/);
    const entries = await historyLength(page);

    await dashboard.timePresentation.click();

    await expect(dashboard.seriesCaption).toHaveText('Quota week');
    expect(stateOf(page)).toBe(`t=all&by=project&p=time,qweek&m=cost.sum&m=calls.count&${chip}&col=none`);
    expect(await historyLength(page)).toBe(entries + 1);
    await expect(dashboard.grains).toHaveText(['Week', 'Day', 'Weekday', 'Hour']);
    expect(await pressed(dashboard.grains)).toEqual(['Week']);
    await expect(dashboard.by).toHaveCSS('opacity', '0.5');

    await dashboard.grain('Hour').click();

    await expect(dashboard.seriesCaption).toHaveText('Hour of day');
    await expect(dashboard.seriesNames.first()).toHaveText(/^\d{2}:00$/);
    expect(stateOf(page)).toContain('p=time,hod');
    expect(await historyLength(page)).toBe(entries + 2);
    // No time falls on an hour's axis.
    await expect(dashboard.runningWeek).toHaveCount(0);

    await dashboard.rowsPresentation.click();

    await expect(dashboard.labels.first()).toHaveText(/^Recipes/);
    expect(stateOf(page)).toBe(`t=all&by=project&m=cost.sum&m=calls.count&${chip}&col=none&o=desc,calls.count`);
    await expect(dashboard.grains).toHaveCount(0);
    await expect(dashboard.by).toHaveCSS('opacity', '1');
    expect(await historyLength(page)).toBe(entries + 3);
  });

  test('offers In order where the By has an order, a point an item along it with no line, and past the points answered a line saying how many there are', async ({
    page,
    people,
    projects,
    collection,
    shell,
    dashboard,
    dashboardBounds,
  }) => {
    const { project, chip } = await load(people, projects, collection, 'tally');
    await shell.open(`${projectAddress(project)}${dashboardAddress(`t=all&by=pturn&m=cost.sum&m=cost.median&${chip}&col=none`)}`);
    await expect(dashboard.presentation).toHaveText(['Rows', 'In order', 'Over time', 'Table']);
    await expect(dashboard.rows).toHaveCount(TALLY.turns);

    await dashboard.orderPresentation.click();

    await expect(dashboard.seriesCaption).toHaveText('Pilot turn, in the order sent →');
    expect(stateOf(page)).toContain('by=pturn&p=order&m=');
    expect(await drawn(dashboard.seriesPanel(0).columns)).toEqual([TALLY.turns]);
    expect(await drawn(dashboard.seriesPanel(1).dots)).toEqual([TALLY.turns]);
    await expect(dashboard.seriesPanel(1).line).toHaveCount(0);
    await expect(dashboard.seriesNames.first()).toHaveText(/^\d{1,2}\/\d{1,2}$/);
    await expect(dashboard.seriesCut).toHaveCount(0);

    // Another state, read with the server's limit at three points.
    await dashboardBounds.set({ points: 3 });
    await dashboard.go(dashboardAddress(`t=all&by=pturn&p=order&m=cost.sum&${chip}&col=none`));

    await expect(dashboard.seriesCut).toHaveText(`The latest 3 of ${TALLY.turns} points`);
    expect(await drawn(dashboard.seriesPanel(0).columns)).toEqual([3]);
  });
});

test.describe('A panel’s title', () => {
  test('is its measure’s heading, which sorts nothing: its menu and its × change the measure, and it is dragged down the chart, a line across the plot marking the drop', async ({
    page,
    people,
    projects,
    collection,
    shell,
    dashboard,
  }) => {
    await setDesktopViewport(page, TALL);
    const { project, chip } = await load(people, projects, collection, 'tally');
    await shell.open(`${projectAddress(project)}${dashboardAddress(`t=all&by=pturn&p=order&m=cost.sum&m=calls.count&m=tokens.sum&${chip}&col=none`)}`);
    await expect(dashboard.measureHeadings).toHaveText(['Cost', 'Calls', 'Tokens']);
    const entries = await historyLength(page);
    const [cost, , tokens] = ['Cost', 'Calls', 'Tokens'].map((name) => dashboard.measure(name));
    await expect(tokens.sort).toHaveCount(0);
    await expect(tokens.arrow).toHaveCount(0);
    await expect(tokens.menu).toBeHidden();
    await tokens.head.hover();
    await expect(tokens.menu).toBeVisible();

    // Lifted and moved over the first panel's upper half.
    const grip = await box(tokens.head);
    const first = await box(cost.head);
    await page.mouse.move(grip.x + 8, grip.y + 10);
    await page.mouse.down();
    await page.mouse.move(grip.x + 14, grip.y - 4, { steps: 3 });
    await page.mouse.move(first.x + 8, first.y + 12, { steps: 5 });
    await expect(dashboard.dragGhost).toHaveText('Tokens');
    const mark = await box(dashboard.dropMark);
    const plot = await box(dashboard.series);
    // Across the plot, over the first panel's heading.
    expect([mark.x, mark.width].map(Math.round)).toEqual([plot.x + 74, plot.width - 92].map(Math.round));
    expect(mark.height).toBe(2);
    expect(mark.y).toBeLessThan(first.y);
    expect(mark.y).toBeGreaterThan(first.y - 24);
    await page.keyboard.press('Escape');
    await expect(dashboard.dropMark).toHaveCount(0);
    await page.mouse.up();
    await expect(dashboard.measureHeadings).toHaveText(['Cost', 'Calls', 'Tokens']);

    await page.mouse.move(grip.x + 8, grip.y + 10);
    await page.mouse.down();
    await page.mouse.move(first.x + 8, first.y + 12, { steps: 8 });
    await expect(dashboard.dropMark).toBeVisible();
    await page.mouse.up();

    await expect(dashboard.measureHeadings).toHaveText(['Tokens', 'Cost', 'Calls']);
    expect(stateOf(page)).toBe(`t=all&by=pturn&p=order&m=tokens.sum&m=cost.sum&m=calls.count&${chip}&col=none`);

    await cost.head.hover();
    await cost.remove.click();
    await expect(dashboard.measureHeadings).toHaveText(['Tokens', 'Calls']);
    await dashboard.measure('Tokens').head.hover();
    await dashboard.measure('Tokens').menu.click();
    await dashboard.paneChoice('aggregate', 'median').click();
    await expect(dashboard.measureHeadings).toHaveText(['Tokens (median)', 'Calls']);
    await expect(dashboard.measurePane).toBeVisible();
    await expect(dashboard.seriesPanel(0).columns).toHaveCount(0);
    expect(await drawn(dashboard.seriesPanel(0).dots)).toEqual([TALLY.turns]);
    expect(await historyLength(page)).toBe(entries);
  });

  test('dragged at a larger UI size has its name at the pointer and its line between the panels', async ({ page, people, projects, collection, shell, dashboard }) => {
    await setDesktopViewport(page, TALL);
    const { project, chip } = await load(people, projects, collection, 'tally');
    await page.addInitScript(() => localStorage.setItem('pilot', JSON.stringify({ size: 4 })));
    await shell.open(`${projectAddress(project)}${dashboardAddress(`t=all&by=pturn&p=order&m=cost.sum&m=calls.count&m=tokens.sum&${chip}&col=none`)}`);
    await expect(dashboard.measureHeadings).toHaveText(['Cost', 'Calls', 'Tokens']);
    const grip = await box(dashboard.measure('Cost').head);
    const last = await box(dashboard.measure('Tokens').head);
    await page.mouse.move(grip.x + 8, grip.y + 10);
    await page.mouse.down();
    // Past the second panel's middle, short of the third's heading.
    const to = { x: grip.x + 40, y: last.y - 30 };
    await page.mouse.move(to.x, to.y, { steps: 8 });

    const ghost = await box(dashboard.dragGhost);
    expect(Math.abs(ghost.x - (to.x - 8))).toBeLessThan(1);
    expect(Math.abs(ghost.y - (to.y - 10))).toBeLessThan(1);
    const mark = await box(dashboard.dropMark);
    expect(Math.abs(last.y - mark.y - 9)).toBeLessThan(4);
    await page.mouse.up();
    await expect(dashboard.measureHeadings).toHaveText(['Calls', 'Cost', 'Tokens']);
  });
});

test.describe('What a series draws', () => {
  const usd = (value: number | null) => figure('usd', value);
  /** What a panel says of its measure, in dollars, beside its title: All and its median. */
  const figures = (answer: Series, j: number) => `All ${usd(answer.all.values[j])} · median ${usd(answer.measures[j].median)} over ${answer.measures[j].over}`;

  test('is the band from the first item it is full at, the median, and the outliers ringed, past 200 dots in view theirs alone, each said beside the title; what is picked in their place asks nothing', {
    tag: '@core',
  }, async ({ page, backendUrl, people, projects, collection, shell, dashboard }) => {
    const { project, chip } = await load(people, projects, collection, 'weeks');
    // Its 204 turns.
    const state = `t=all&by=pturn&p=order&m=cost.sum&m=cost.median&${chip}&col=none`;
    await shell.open(`${projectAddress(project)}${dashboardAddress(state)}`);

    await expect(dashboard.seriesPanels).toHaveCount(2);
    const answer = await answered(page, backendUrl, state);
    const [cost, calls] = [dashboard.seriesPanel(0), dashboard.seriesPanel(1)];
    const outliers = answer.measures.map((measure) => [measure.outliers.length]);
    expect(outliers.flat().every((count) => count > 0)).toBe(true);
    expect([await drawn(cost.columns), await drawn(cost.rings)]).toEqual([[204], outliers[0]]);
    expect([await drawn(calls.dots), await drawn(calls.rings)]).toEqual([outliers[1], outliers[1]]);
    for (const panel of [cost, calls]) await expect(panel.medianName).toHaveText('median');
    const band = 'band: rolling median and IQR of the previous 10 Pilot turns, from the 16th on';
    await expect(dashboard.seriesSaid).toHaveText([`${figures(answer, 0)} · ${band}`, `${figures(answer, 1)} · 204 Pilot turns, the outliers alone as dots · ${band}`]);
    // Both begin at the sixteenth of the points.
    const plot = await box(dashboard.series);
    for (const part of [cost.band, cost.rolling]) expect(await part.evaluate((path: SVGPathElement) => path.getBBox().x)).toBeCloseTo(74 + (15.5 * (plot.width - 92)) / 204, 1);

    const series = dashboard.seriesReads();
    await dashboard.go(dashboardAddress(`${state}&dw=dots:all`));

    await expect.poll(() => drawn(calls.dots)).toEqual([204]);
    expect(await drawn(calls.rings)).toEqual(outliers[1]);
    await expect(dashboard.seriesSaid.nth(1)).toHaveText(`${figures(answer, 1)} · ${band}`);

    await dashboard.go(dashboardAddress(`${state}&dw=dots:none,med:off,band:off`));

    await expect(calls.dots).toHaveCount(0);
    for (const panel of [cost, calls]) for (const part of [panel.rings, panel.band, panel.rolling, panel.median, panel.medianName]) await expect(part).toHaveCount(0);
    await expect(dashboard.seriesSaid.first()).toHaveText(figures(answer, 0));
    expect(series()).toEqual([]);
  });

  test('is a dot an item within its day, and past the dots answered a line saying how many there are, the band reading those left out', async ({
    page,
    backendUrl,
    people,
    projects,
    collection,
    shell,
    dashboard,
    dashboardBounds,
  }) => {
    const { project, chip } = await load(people, projects, collection, 'weeks');
    const over = (measures: string) => `t=all&by=project&p=time,day&${measures}&${chip}&col=none&dw=dots:all`;
    const state = over('m=cost.median.pturn&m=calls.count');
    await shell.open(`${projectAddress(project)}${dashboardAddress(state)}`);

    await expect(dashboard.seriesPanels).toHaveCount(2);
    const [turns, calls] = [dashboard.seriesPanel(0), dashboard.seriesPanel(1)];
    const whole = await answered(page, backendUrl, state);
    expect(await drawn(turns.dots)).toEqual([204]);
    await expect(turns.line).toHaveCount(0);
    // Ten turns a day: the band begins in the second of its twenty days, and breaks between two.
    expect(await drawn(turns.rolling)).toEqual([19]);
    // Over time the points themselves have none.
    await expect(calls.band).toHaveCount(0);
    await expect(dashboard.seriesSaid.first()).toHaveText(
      `${figures(whole, 0)} · 204 Pilot turns as dots · band: rolling median and IQR of the previous 10 Pilot turns, from the 16th on`,
    );
    await expect(dashboard.seriesDotsCut).toHaveCount(0);

    // Another state, read with the server's limit at 25 dots.
    await dashboardBounds.set({ dots: 25 });
    const cut = over('m=cost.median.pturn');
    await dashboard.go(dashboardAddress(cut));

    await expect(dashboard.seriesDotsCut).toHaveText(['The latest 25 of 204 dots of Cost per Pilot turn (median)']);
    expect(await drawn(turns.dots)).toEqual([25]);
    const latest = await answered(page, backendUrl, cut);
    await expect(dashboard.seriesSaid).toHaveText([
      `${figures(latest, 0)} · 25 Pilot turns as dots · band: rolling median and IQR of the previous 10 Pilot turns, warmed up on 15 before the first drawn, from the first on`,
    ]);
  });

  test('is with the columns off a sum’s point a bucket in its color, joined over time; Relative reads each panel in multiples of its median, its line 1×; neither asks anything', async ({
    page,
    backendUrl,
    people,
    projects,
    collection,
    shell,
    dashboard,
  }) => {
    const { project, chip } = await load(people, projects, collection, 'weeks');
    const state = `t=all&by=project&p=time,day&m=cost.sum&m=calls.count&${chip}&col=source`;
    await shell.open(`${projectAddress(project)}${dashboardAddress(state)}`);
    const cost = dashboard.seriesPanel(0);
    await expect(cost.columns).not.toHaveCount(0);
    await expect(cost.line).toHaveCount(0);
    const answer = await answered(page, backendUrl, state);
    const series = dashboard.seriesReads();

    await dashboard.go(dashboardAddress(`${state}&dw=cols:off`));

    await expect(cost.line).toHaveCount(1);
    await expect(cost.columns).toHaveCount(0);
    const sources = answer.color!.values.map((_, source) => answer.points.filter((point) => point.color === source).length).filter((count) => count > 0);
    expect(await drawn(cost.dots)).toEqual(sources);
    expect(sources.reduce((sum, count) => sum + count, 0)).toBe(answer.points.length);

    const largest = Math.max(...answer.points.map((point) => point.values[0]!));
    const median = answer.measures[0].median!;
    await expect(cost.scale).toHaveText(['0', usd(largest / 2), usd(largest)]);
    const line = await cost.line.getAttribute('d');

    await dashboard.relative.click();

    await expect(cost.medianName).toHaveText('1×');
    await expect(cost.scale).toHaveText(['0', multiple(largest / 2 / median), multiple(largest / median)]);
    expect(await cost.line.getAttribute('d')).toBe(line);
    // What it says of itself is in the measure's own figures.
    await expect(dashboard.seriesSaid.first()).toHaveText(figures(answer, 0));
    expect(series()).toEqual([]);
  });

  test('is said beside its title in the room the title leaves, whole in its tooltip', async ({ people, projects, collection, shell, dashboard }) => {
    const { project, chip } = await load(people, projects, collection, 'tally');
    await shell.open(`${projectAddress(project)}${dashboardAddress(`t=all&by=pturn&p=order&m=cost.sum&${chip}&col=none`)}`);
    const said = dashboard.seriesSaid;
    await expect(said).toHaveText(/ · band withheld: 5 Pilot turns, drawn from the 16th on$/);
    await dashboard.main.evaluate((main) => (main.style.width = '400px'));
    await expect.poll(async () => (await box(dashboard.series)).width).toBeLessThan(400);

    const [plot, title, words] = [await box(dashboard.series), await box(dashboard.measure('Cost').head), await box(said)];
    expect(words.x).toBeGreaterThanOrEqual(title.x + title.width);
    expect(words.x + words.width).toBeLessThanOrEqual(plot.x + plot.width - 18 + 0.5);
    expect(await said.evaluate((element) => element.scrollWidth > element.clientWidth)).toBe(true);
    // The title keeps its room, its name uncut.
    expect(await dashboard.measureHeadings.evaluate((name) => name.scrollWidth <= name.clientWidth)).toBe(true);
    expect(await said.getAttribute('title')).toBe(await said.textContent());
  });
});

test.describe('The plot', () => {
  test('is painted by hand into a node the page leaves alone: a render of the card touches none of it, a new width paints it anew, down to 320 px', async ({
    people,
    projects,
    collection,
    shell,
    dashboard,
  }) => {
    const { project, chip } = await load(people, projects, collection, 'tally');
    await shell.open(`${projectAddress(project)}${dashboardAddress(`t=all&by=pturn&p=order&m=cost.sum&m=calls.count&${chip}&col=none`)}`);
    await expect(dashboard.seriesPanels).toHaveCount(2);
    const keep = () => dashboard.series.evaluate((plot) => plot.querySelectorAll('*').forEach((node) => node.classList.add('kept')));
    const kept = () => dashboard.series.evaluate((plot) => Array.from(plot.querySelectorAll('*')).every((node) => node.classList.contains('kept')));
    await keep();

    // The heading's panel opened: the card renders.
    await dashboard.measure('Cost').head.hover();
    await dashboard.measure('Cost').menu.click();
    await expect(dashboard.measurePane).toBeVisible();
    expect(await kept()).toBe(true);
    await dashboard.measurePaneClose.click();

    // The main area narrowed, as the drawer beside it will: the chart at the width it is left.
    const wide = (await box(dashboard.series)).width;
    await dashboard.main.evaluate((main) => (main.style.width = '700px'));
    await expect.poll(async () => (await box(dashboard.series)).width).toBeLessThan(700);
    expect(await kept()).toBe(false);
    const card = await box(dashboard.card);
    const narrow = await box(dashboard.series);
    expect(narrow.width).toBeLessThan(wide);
    expect(card.x + card.width - (narrow.x + narrow.width)).toBeCloseTo(narrow.x - card.x, 0);
    await dashboard.main.evaluate((main) => (main.style.width = '300px'));
    await expect.poll(async () => (await box(dashboard.series)).width).toBe(320);
    expect(await drawn(dashboard.seriesPanel(0).columns)).toEqual([TALLY.turns]);
  });
});

test.describe('A series’ read', () => {
  const isSeries = (path: string) => path === '/api/dashboard/series';

  test('is its own, keyed without the look: a look asks nothing, the walk’s event reads it again in place, a tab out of sight holds it, and no rows are asked', async ({
    page,
    people,
    projects,
    collection,
    shell,
    dashboard,
    deploymentSse,
  }) => {
    const { project, four, more } = await load(people, projects, collection, 'tally');
    const state = `t=all&by=pturn&p=order&m=cost.sum&${four}&col=none`;
    const fetches = new PageFetches(page);
    const rows = dashboard.rowsReads();
    await shell.open(`${projectAddress(project)}${dashboardAddress(state)}`);
    await deploymentSse.ensureConnected();
    await expect(dashboard.seriesPanels).toHaveCount(1);
    await fetches.landed();
    const series = dashboard.seriesAnswered();

    await dashboard.go(dashboardAddress(`${state}&rel=1&dw=med:off`));
    await expect(dashboard.relative).toHaveAttribute('aria-pressed', 'true');
    await page.evaluate(() => undefined);
    expect(series()).toEqual([]);

    await more();
    const heard = waitForSseEvent(page, { streamId: 'collection_changed', phase: 'message', event: 'collection_changed' });
    expect((await collection.walk()).announced).toBe(true);
    await heard;
    await expect.poll(() => drawn(dashboard.seriesPanel(0).columns)).toEqual([TALLY.turns * 2]);
    expect(series()).toEqual([state]);

    // A second tab, and the walk's event under it: the series held, read again as its tab is brought back.
    await dashboard.newView.click();
    await expect(dashboard.panel).toBeVisible();
    await dashboard.lineTab('Pilot turn').click();
    await expect(dashboard.seriesPanels).toHaveCount(1);
    await page.evaluate(() => undefined);
    expect(series()).toEqual([state]);
    await dashboard.newView.click();
    await expect(dashboard.panel).toBeVisible();
    await more();
    const heardAgain = waitForSseEvent(page, { streamId: 'collection_changed', phase: 'message', event: 'collection_changed' });
    expect((await collection.walk()).announced).toBe(true);
    await heardAgain;
    await page.evaluate(() => undefined);
    expect(series()).toEqual([state]);
    await dashboard.lineTab('Pilot turn').click();
    await expect.poll(() => series()).toEqual([state, state]);
    await fetches.landed();
    expect(rows()).toEqual([]);
  });

  test('on its way leaves the table it follows drawn, as a table, until it has come', async ({ page, people, projects, collection, shell, dashboard }) => {
    const { project, chip } = await load(people, projects, collection, 'tally');
    const state = `t=all&by=pturn&p=table&m=cost.sum&${chip}&col=none`;
    await shell.open(`${projectAddress(project)}${dashboardAddress(state)}`);
    await expect(dashboard.tableRows).toHaveCount(TALLY.turns);
    const restore = await slowNetwork(page, 2000);
    const asked = page.waitForRequest((request) => isSeries(new URL(request.url()).pathname));

    await dashboard.orderPresentation.click();

    await asked;
    await expect(dashboard.card).toHaveAttribute('aria-busy', 'true');
    await expect(dashboard.tableRows).toHaveCount(TALLY.turns);
    await expect(dashboard.rows).toHaveCount(0);
    await restore();
    await expect(dashboard.seriesPanels).toHaveCount(1);
    await expect(dashboard.table).toHaveCount(0);
  });
});
