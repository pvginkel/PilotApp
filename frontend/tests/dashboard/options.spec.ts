/**
 * Options (F164.2), an icon after Relative, greyed for rows and a table, and its one panel, which stays
 * open over a change. A series' columns, dots, medians and band, each a choice that takes the entry in
 * place and asks nothing; a part none of the points in view can draw greyed; behind the circled i what
 * the automatic choice of the dots chose, of those in view; the band's length, two fields, which alone
 * asks the series again; and a switch per kind of marker with its count in view. And the markers (F164.3):
 * dashed lines at their moments, their labels where they meet no other, the pointer's panel naming those
 * of its point. The rules' own spec is `options-rules.spec.ts`. The figures are the weeks', whose third
 * has eight markers, and the tally's, on two projects of the spec's own.
 */

import type { Locator, Page } from '@playwright/test';
import type { components } from '@/lib/api/generated/types';
import { test, expect } from '../support/fixtures';
import { TALLY, type Collection } from '../support/collection';
import { makeUnique } from '../support/helpers';
import { dashboardAddress, type DashboardPage } from '../support/page-objects/dashboard-page';
import type { People } from '../support/people';
import { projectAddress, type Projects } from '../support/projects';
import { setDesktopViewport } from '../support/screen';

type Series = components['schemas']['SeriesResponseSchema.7edbcdf'];

/** The days of the weeks that hold work, and the first of the third week's five. */
const DAYS = 20;
const THIRD = 10;

const TALL = { width: 1500, height: 1100 };

/** The scenario loaded on two projects of the person's, and the chip that keeps them. */
async function load(people: People, projects: Projects, collection: Collection, scenario: 'tally' | 'weeks') {
  const me = await people.signIn();
  const ids: string[] = [];
  for (const name of ['Recipes', 'Bikes']) ids.push(await projects.make({ name: makeUnique(name), members: [me.handle!] }));
  await collection.loadScenario(scenario, { 'recipe-box': ids[0], 'bike-log': ids[1] });
  return { project: ids[0], chip: `c=project:${[...ids].sort().join(',')}` };
}

/** The view `state` open and standing where it stays, its series drawn. */
async function open(shell: { open: (to: string) => Promise<unknown> }, dashboard: DashboardPage, project: string, state: string) {
  await shell.open(`${projectAddress(project)}${dashboardAddress(state)}`);
  await dashboard.settled();
  await expect(dashboard.seriesPanels).not.toHaveCount(0);
}

async function answered(page: Page, backendUrl: string, state: string): Promise<Series> {
  const response = await page.request.get(`${backendUrl}/api/dashboard/series`, { params: { state } });
  expect(response.status(), await response.text()).toBe(200);
  return (await response.json()) as Series;
}

/** The state the address names, its tab's id read off. */
const stateOf = (page: Page) => decodeURIComponent(new URL(page.url()).hash.replace(/^#dash\/[^/=]+\//, ''));

const historyLength = (page: Page) => page.evaluate(() => history.length);

const box = async (locator: Locator) => (await locator.boundingBox())!;

const isOn = (option: Locator) => option.getAttribute('aria-checked').then((on) => on === 'true');

const pressed = (buttons: Locator) => buttons.evaluateAll((all) => all.filter((button) => button.getAttribute('aria-pressed') === 'true').map((button) => button.textContent));

/** How many marks the paths of `marks` draw, each from its own `M`. */
const drawn = (marks: Locator) => marks.evaluateAll((paths) => paths.reduce((sum, path) => sum + path.getAttribute('d')!.split('M').length - 1, 0));

test.describe('Options', () => {
  test('opens over a series and stays open over each change, which takes the entry in place, keeps the focus and asks nothing; a reload brings what was chosen back', { tag: '@core' }, async ({
    page,
    people,
    projects,
    collection,
    shell,
    dashboard,
  }) => {
    const { project, chip } = await load(people, projects, collection, 'weeks');
    const state = `t=all&by=pturn&p=order&m=cost.sum&${chip}&col=none`;
    await open(shell, dashboard, project, state);
    const cost = dashboard.seriesPanel(0);
    const reads = dashboard.dashboardReads();
    const entries = await historyLength(page);

    await dashboard.options.click();

    await expect(dashboard.optionsPanel).toBeVisible();
    for (const part of ['cols', 'med', 'band'] as const) expect(await isOn(dashboard.option(part))).toBe(true);
    // A sum draws its columns, and so no dots.
    await expect(dashboard.dotsOption).toHaveAttribute('title', 'No panel here draws dots: a sum draws columns');
    await expect(dashboard.dotsChoice('all')).toBeDisabled();
    await expect(dashboard.dotsInfo).toHaveCount(0);

    await dashboard.option('cols').click();
    await expect(cost.columns).toHaveCount(0);
    await expect(dashboard.option('cols')).toBeFocused();
    await expect(dashboard.dotsChoice('none')).toBeEnabled();
    await dashboard.dotsChoice('none').click();
    await expect(cost.dots).toHaveCount(0);
    await dashboard.option('med').click();
    for (const part of [cost.median, cost.rolling]) await expect(part).toHaveCount(0);
    await expect(cost.band).toHaveCount(1);
    await dashboard.option('band').click();
    await expect(cost.band).toHaveCount(0);

    await expect(dashboard.optionsPanel).toBeVisible();
    for (const part of ['cols', 'med', 'band'] as const) expect(await isOn(dashboard.option(part))).toBe(false);
    expect(await pressed(dashboard.dotsOption.getByRole('button'))).toEqual(['None']);
    // The length goes with the band.
    await expect(dashboard.bandReads).toBeDisabled();
    await expect(dashboard.bandBefore).toBeDisabled();
    const chosen = `${state}&dw=dots:none,cols:off,med:off,band:off`;
    expect(stateOf(page)).toBe(chosen);
    expect(await historyLength(page)).toBe(entries);
    expect(reads()).toEqual([]);

    await page.reload();
    await expect(dashboard.seriesPanels).toHaveCount(1);
    expect(stateOf(page)).toBe(chosen);
    await expect(dashboard.optionsPanel).toHaveCount(0);
    await expect(cost.columns).toHaveCount(0);
    await dashboard.options.click();
    await dashboard.option('cols').click();
    expect(await drawn(cost.columns)).toBe(204);
  });

  test('is greyed over rows and a table, which have nothing to choose, and its panel closes with a press outside it, Esc and its cross', async ({ page, people, projects, collection, shell, dashboard }) => {
    const { project, chip } = await load(people, projects, collection, 'tally');
    await shell.open(`${projectAddress(project)}${dashboardAddress(`t=all&by=pturn&m=cost.sum&${chip}&col=none`)}`);
    await expect(dashboard.rows).toHaveCount(TALLY.turns);

    // After Relative, before the table's own tools.
    const ends = async () => (await box(dashboard.relative)).x < (await box(dashboard.options)).x;
    expect(await ends()).toBe(true);
    for (const presentation of [dashboard.rowsPresentation, dashboard.tablePresentation]) {
      await presentation.click();
      await expect(presentation).toHaveAttribute('aria-pressed', 'true');
      await expect(dashboard.options).toHaveAttribute('aria-disabled', 'true');
      await expect(dashboard.options).toHaveAttribute('title', 'Options: rows and a table draw nothing to choose');
      await dashboard.options.click({ force: true });
      await expect(dashboard.optionsPanel).toHaveCount(0);
    }
    expect((await box(dashboard.options)).x).toBeLessThan((await box(dashboard.copy)).x);

    await dashboard.orderPresentation.click();
    await expect(dashboard.seriesPanels).toHaveCount(1);
    await expect(dashboard.options).not.toHaveAttribute('aria-disabled');
    for (const close of [() => dashboard.seriesCaption.click(), () => page.keyboard.press('Escape'), () => dashboard.optionsClose.click()]) {
      await dashboard.options.click();
      await expect(dashboard.optionsPanel).toBeVisible();
      await close();
      await expect(dashboard.optionsPanel).toHaveCount(0);
    }

    // The view back on rows under it takes the panel away.
    await dashboard.options.click();
    await expect(dashboard.optionsPanel).toBeVisible();
    await page.goBack();
    await expect(dashboard.table).toBeVisible();
    await expect(dashboard.optionsPanel).toHaveCount(0);
  });

  test('greys what no point in view can draw, a press on it changing nothing', async ({ page, people, projects, collection, shell, dashboard }) => {
    const { project, chip } = await load(people, projects, collection, 'weeks');
    // A ratio by the weekday, whose values come round again.
    const state = `t=all&by=project&p=time,weekday&m=r:overhead&${chip}&col=none`;
    await open(shell, dashboard, project, state);

    await dashboard.options.click();

    await expect(dashboard.option('cols')).toHaveAttribute('title', 'No measure here draws columns: a sum does');
    await expect(dashboard.option('band')).toHaveAttribute('title', 'No panel here has a band');
    for (const part of ['cols', 'band'] as const) {
      await expect(dashboard.option(part)).toHaveAttribute('aria-disabled', 'true');
      await dashboard.option(part).click({ force: true });
      expect(await isOn(dashboard.option(part))).toBe(true);
    }
    await expect(dashboard.option('med')).not.toHaveAttribute('aria-disabled');
    await expect(dashboard.optionGroup('Markers')).toHaveCount(0);
    expect(stateOf(page)).toBe(state);
  });
});

test.describe('The choice of the dots', () => {
  test('is automatic until picked, its circled i saying what it chose of those in view, in a window anew; a pick is written though it changes nothing', async ({ page, people, projects, collection, shell, dashboard }) => {
    await setDesktopViewport(page, TALL);
    const { project, chip } = await load(people, projects, collection, 'weeks');
    const state = `t=all&by=pturn&p=order&m=cost.median&${chip}&col=none`;
    await open(shell, dashboard, project, state);
    const choices = dashboard.dotsOption.getByRole('group', { name: 'Dots' }).getByRole('button');

    await dashboard.options.click();
    expect(await pressed(choices)).toEqual(['The outliers']);
    await dashboard.dotsInfo.click();
    await expect(dashboard.dotsInfoWords).toHaveText('Automatic: 204 dots in view, more than 200, so the outliers alone');
    // Esc closes the words alone, and then the panel.
    await page.keyboard.press('Escape');
    await expect(dashboard.dotsInfoWords).toHaveCount(0);
    await expect(dashboard.optionsPanel).toBeVisible();
    await page.keyboard.press('Escape');

    await dashboard.windowTool('in').click();
    await expect(dashboard.inViewWords).toHaveText(/ · 102 of 204 Pilot turns \(zoomed\)$/);
    await expect.poll(() => drawn(dashboard.seriesPanel(0).dots)).toBe(102);
    await dashboard.options.click();
    expect(await pressed(choices)).toEqual(['All']);
    await dashboard.dotsInfo.click();
    await expect(dashboard.dotsInfoWords).toHaveText('Automatic: 102 dots in view, so every one');
    await page.keyboard.press('Escape');

    await dashboard.dotsChoice('all').click();

    await expect(dashboard.dotsInfo).toHaveCount(0);
    expect(await pressed(choices)).toEqual(['All']);
    expect(stateOf(page)).toMatch(/&dw=dots:all&z=[\d.]+,[\d.]+$/);
    await page.keyboard.press('Escape');
    await dashboard.windowTool('fit').click();
    // Picked, it holds past 200.
    await expect.poll(() => drawn(dashboard.seriesPanel(0).dots)).toBe(204);
  });
});

test.describe('The band’s length', () => {
  test('is two numbers, live though the band draws nothing: a shorter one brings it back; it asks the series alone, in place of the entry, the panel open; what is no number gives way', async ({
    page,
    people,
    projects,
    collection,
    shell,
    dashboard,
  }) => {
    const { project, chip } = await load(people, projects, collection, 'tally');
    const state = `t=all&by=pturn&p=order&m=cost.sum&${chip}&col=none`;
    await open(shell, dashboard, project, state);
    const cost = dashboard.seriesPanel(0);
    const [addresses, rows, series, counts] = [dashboard.addressReads(), dashboard.rowsReads(), dashboard.seriesReads(), dashboard.countsReads()];
    const entries = await historyLength(page);

    await dashboard.options.click();
    await expect(dashboard.option('band')).toHaveAttribute('title', 'Too few items here for the band’s length');
    await expect(cost.band).toHaveCount(0);
    await expect(dashboard.bandReads).toHaveValue('10');
    await expect(dashboard.bandBefore).toHaveValue('15');

    await dashboard.bandReads.fill('3');
    // Typed on, it is no length yet.
    expect(stateOf(page)).toBe(state);
    await dashboard.bandReads.press('Tab');
    await expect(dashboard.bandBefore).toBeFocused();
    await dashboard.bandBefore.fill('2');
    await dashboard.bandBefore.press('Enter');

    await expect(cost.band).toHaveCount(1);
    await expect(dashboard.seriesSaid).toHaveText(/ · band: rolling median and IQR of the previous 3 Pilot turns, from the 3rd on$/);
    await expect(dashboard.option('band')).not.toHaveAttribute('aria-disabled');
    await expect(dashboard.bandBefore).toBeFocused();
    const shorter = state.replace('&col=none', '&col=none&roll=3,2');
    expect(stateOf(page)).toBe(shorter);
    expect(await historyLength(page)).toBe(entries);
    expect(series()).toEqual([state.replace('&col=none', '&col=none&roll=3,15'), shorter]);
    expect([addresses(), rows(), counts()]).toEqual([[], [], []]);

    for (const none of ['', '0', '2.5']) {
      await dashboard.bandReads.fill(none);
      await dashboard.bandReads.press('Enter');
      await expect(dashboard.bandReads).toHaveValue('3');
    }
    await dashboard.bandReads.press('ArrowUp');
    await expect(dashboard.seriesSaid).toHaveText(/ previous 4 Pilot turns/);
    expect(stateOf(page)).toBe(shorter.replace('3,2', '4,2'));
    expect(series()).toHaveLength(3);
  });
});

test.describe('The markers', () => {
  test('stand as dashed lines at their moments, a version first seen and a change of a role’s model apart, no label over another; the pointer names those of its point, six at the most', async ({
    page,
    backendUrl,
    people,
    projects,
    collection,
    shell,
    dashboard,
  }) => {
    await setDesktopViewport(page, TALL);
    const { project, chip } = await load(people, projects, collection, 'weeks');
    const by = (grain: string) => `t=all&by=project&p=time,${grain}&m=cost.sum&${chip}&col=none`;
    await open(shell, dashboard, project, by('day'));
    const { markers } = await answered(page, backendUrl, by('day'));
    expect(markers).toHaveLength(8);

    await expect(dashboard.seriesMarkers).toHaveCount(8);
    const shifts = dashboard.series.locator('line.marker.shift');
    await expect(shifts).toHaveCount(2);
    const colors = await Promise.all([shifts.first(), dashboard.series.locator('line.marker:not(.shift)').first()].map((line) => line.evaluate((each) => getComputedStyle(each).stroke)));
    expect(new Set(colors).size).toBe(2);
    // Each within the place of its day, the five of the third week.
    const surface = await box(dashboard.seriesSurface);
    const day = surface.width / DAYS;
    const places = await dashboard.seriesMarkers.evaluateAll((lines) => lines.map((line) => Number(line.getAttribute('x1'))));
    for (const x of places) {
      expect(x - 74).toBeGreaterThan(THIRD * day);
      expect(x - 74).toBeLessThan((THIRD + 5) * day);
    }

    const labelled = await dashboard.seriesMarkerLabels.evaluateAll((all) => all.map((label) => (label as SVGTextElement).getBBox()).map(({ x, y, width, height }) => ({ x, y, width, height })));
    expect(labelled.length).toBeGreaterThan(1);
    expect(labelled.length).toBeLessThan(8);
    for (const [index, one] of labelled.entries()) {
      for (const other of labelled.slice(index + 1)) {
        const apart = one.x + one.width <= other.x || other.x + other.width <= one.x || Math.abs(one.y - other.y) > 6;
        expect(apart, JSON.stringify([one, other])).toBe(true);
      }
    }
    await expect(dashboard.seriesMarkerLabels.filter({ hasText: 'claude-code version 2.1.321' })).toHaveCount(1);

    // The third week's Friday, the first of them.
    const at = (place: number, count: number) => [Math.round(surface.x + ((place + 0.5) * surface.width) / count), Math.round(surface.y + 120)] as const;
    await page.mouse.move(...at(THIRD, DAYS));
    await expect(dashboard.tipHeads).toHaveText([/^Fri /, /^\d markers$/]);
    const lines = (await dashboard.tipLines()).filter((line) => !line.startsWith('Cost'));
    expect(lines).toEqual(
      expect.arrayContaining([
        expect.stringMatching(/^claude-code version 2\.1\.321, first seen \d{1,2} [A-Z][a-z]{2}( \d{4})? \d{2}:\d{2} \(the one before it: 2\.1\.318\)$/),
        expect.stringMatching(/^cook: claude-opus-4-5 high → claude-opus-5-5 medium, from /),
      ]),
    );
    await page.mouse.move(...at(0, DAYS));
    await expect(dashboard.tipHeads).toHaveCount(1);

    // The week holds all eight.
    await dashboard.go(dashboardAddress(by('qweek')));
    await expect(dashboard.seriesCaption).toHaveText('Quota week');
    await expect(dashboard.seriesMarkers).toHaveCount(8);
    await page.mouse.move(...at(2, 4));
    await expect(dashboard.tipHeads.last()).toHaveText('8 markers');
    const named = await dashboard.tipLines();
    expect(named.at(-1)).toBe('and 2 more');
    await expect(dashboard.tip.locator('.marker')).toHaveCount(6);
  });

  test('have a switch per kind, its count of those in view; one turned off is drawn and named nowhere, in place of the entry, and asks nothing', async ({ page, backendUrl, people, projects, collection, shell, dashboard }) => {
    await setDesktopViewport(page, TALL);
    const { project, chip } = await load(people, projects, collection, 'weeks');
    const state = `t=all&by=project&p=time,day&m=cost.sum&${chip}&col=none`;
    await open(shell, dashboard, project, state);
    const { points } = await answered(page, backendUrl, state);
    const [reads, series] = [dashboard.dashboardReads(), dashboard.seriesReads()];
    const entries = await historyLength(page);

    await dashboard.options.click();
    expect(await dashboard.kindOptions('Markers')).toEqual(['claude-code version 5', 'plugin:pantry version 1', 'Model and effort 2']);

    await dashboard.option('marker.claude_code_version').click();

    await expect(dashboard.seriesMarkers).toHaveCount(3);
    await expect(dashboard.optionsPanel).toBeVisible();
    expect(await dashboard.kindOptions('Markers')).toEqual(['claude-code version 5', 'plugin:pantry version 1', 'Model and effort 2']);
    expect(await isOn(dashboard.option('marker.claude_code_version'))).toBe(false);
    // Every other kind of the catalogue's.
    const shown = /&mk=([^&]+)$/.exec(stateOf(page))![1].split(',');
    expect(shown).toEqual(expect.arrayContaining(['model', 'plugin_pantry_version']));
    expect(shown).not.toContain('claude_code_version');
    expect(await historyLength(page)).toBe(entries);
    expect(reads()).toEqual([]);
    await page.keyboard.press('Escape');

    // From the fourth week's days on none is in view; the kinds stand.
    const from = points[THIRD + 5];
    await dashboard.go(dashboardAddress(`${stateOf(page)}&z=${Date.parse(from.starts_at!) / 1000},${Date.parse(points.at(-1)!.ends_at!) / 1000}`));
    await expect(dashboard.inViewWords).toHaveText(/ · 5 of 20 days \(zoomed\)$/);
    await expect(dashboard.seriesMarkers).toHaveCount(0);
    await dashboard.options.click();
    expect(await dashboard.kindOptions('Markers')).toEqual(['claude-code version 0', 'plugin:pantry version 0', 'Model and effort 0']);
    await dashboard.option('marker.claude_code_version').click();
    // Every kind again is no choice.
    await expect.poll(() => stateOf(page)).not.toContain('mk=');
    await page.keyboard.press('Escape');

    await dashboard.windowTool('fit').click();
    await expect(dashboard.seriesMarkers).toHaveCount(8);
    expect(series()).toEqual([]);
    expect(await historyLength(page)).toBe(entries + 1);
  });

  test('picked, are painted with the plot, which a render of the card leaves alone, and follow a drag that zooms', async ({ page, people, projects, collection, shell, dashboard }) => {
    await setDesktopViewport(page, TALL);
    const { project, chip } = await load(people, projects, collection, 'weeks');
    await open(shell, dashboard, project, `t=all&by=project&p=time,day&m=cost.sum&m=calls.count&${chip}&col=none&mk=model`);
    await expect(dashboard.seriesMarkers).toHaveCount(2);
    await dashboard.series.evaluate((plot) => plot.querySelectorAll('*').forEach((node) => node.classList.add('kept')));
    const kept = () => dashboard.series.evaluate((plot) => Array.from(plot.querySelectorAll('*')).every((node) => node.classList.contains('kept')));

    // The heading's panel opened: the card renders.
    await dashboard.measure('Cost').head.hover();
    await dashboard.measure('Cost').menu.click();
    await expect(dashboard.measurePane).toBeVisible();
    expect(await kept()).toBe(true);
    await dashboard.measurePaneClose.click();

    const { x, y, width } = await box(dashboard.seriesSurface);
    const place = (at: number) => [Math.round(x + (at * width) / DAYS), Math.round(y + 120)] as const;
    await page.mouse.move(...place(THIRD + 0.1));
    await page.mouse.down({ button: 'right' });
    // Under the hand the plot is painted in its window: the whole axis stands still.
    await page.mouse.move(...place(THIRD + 2), { steps: 3 });
    await page.mouse.up({ button: 'right' });
    await expect(dashboard.seriesMarkers).toHaveCount(2);

    await page.mouse.move(...place(THIRD + 0.2));
    await page.mouse.down();
    await page.mouse.move(...place(THIRD + 1.8), { steps: 3 });
    await page.mouse.up();
    await expect(dashboard.inViewWords).toHaveText(/ · 2 of 20 days \(zoomed\)$/);
    await expect(dashboard.seriesMarkers).toHaveCount(2);
    // Wide enough now, both have their labels.
    await expect(dashboard.seriesMarkerLabels).toHaveCount(2);
  });
});
