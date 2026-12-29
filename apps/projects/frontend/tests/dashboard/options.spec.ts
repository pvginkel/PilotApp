/**
 * Options (F164.2), an icon after Relative and its one panel, over a series the API answers: it stays
 * open over a change, each taking the entry in place; what the chart draws and the kinds of its markers
 * (F164.3), which the catalogue names and the answer counts, ask nothing, and the band's length asks the
 * series alone; what was chosen is back after a reload. A render of the card leaves the plot alone, and
 * over rows Options is greyed. What each part draws and offers is the unit suite's, options, series-options
 * and series-chart-markers `.browser.test.tsx` beside the components. The figures are the weeks', on two
 * projects of the spec's own.
 */

import type { Locator, Page } from '@playwright/test';
import { test, expect } from '../support/fixtures';
import type { Collection } from '../support/collection';
import { makeUnique } from '../support/helpers';
import { dashboardAddress } from '../support/page-objects/dashboard-page';
import type { People } from '../support/people';
import { projectAddress, type Projects } from '../support/projects';

/** The weeks loaded on two projects of the person's, and the chip that keeps them. */
async function load(people: People, projects: Projects, collection: Collection) {
  const me = await people.signIn();
  const ids: string[] = [];
  for (const name of ['Recipes', 'Bikes']) ids.push(await projects.make({ name: makeUnique(name), members: [me.handle!] }));
  await collection.loadScenario('weeks', { 'recipe-box': ids[0], 'bike-log': ids[1] });
  return { project: ids[0], chip: `c=project:${[...ids].sort().join(',')}` };
}

/** The state the address names, its tab's id read off. */
const stateOf = (page: Page) => decodeURIComponent(new URL(page.url()).hash.replace(/^#dash\/[^/=]+\//, ''));

const historyLength = (page: Page) => page.evaluate(() => history.length);

/** How many marks the paths of `marks` draw, each from its own `M`. */
const drawn = (marks: Locator) => marks.evaluateAll((paths) => paths.reduce((sum, path) => sum + path.getAttribute('d')!.split('M').length - 1, 0));

test.describe('Options', () => {
  test('opens over a series and stays open over each change, which takes the entry in place, keeps the focus and asks nothing, but the band’s length, which asks the series; a reload brings what was chosen back', { tag: ['@core', '@persist'] }, async ({
    page,
    people,
    projects,
    collection,
    shell,
    dashboard,
  }) => {
    const { project, chip } = await load(people, projects, collection);
    const state = `t=all&by=pturn&p=order&m=cost.sum&${chip}&col=none`;
    await shell.open(`${projectAddress(project)}${dashboardAddress(state)}`);
    await dashboard.settled();
    await expect(dashboard.seriesPanels).toHaveCount(1);
    const cost = dashboard.seriesPanel(0);
    const reads = dashboard.dashboardReads();
    const entries = await historyLength(page);

    await dashboard.options.click();
    await expect(dashboard.optionsPanel).toBeVisible();
    await dashboard.bandReads.fill('5');
    await dashboard.bandReads.press('Enter');
    await expect(dashboard.seriesSaid).toHaveText(/ · band: rolling median and IQR of the previous 5 Pilot turns, from the \w+ on$/);
    const rolled = `${state}&roll=5,15`;
    expect(stateOf(page)).toBe(rolled);
    expect(reads()).toEqual([`/api/projects/ui/dashboard/series ${rolled}`]);

    await dashboard.option('cols').click();
    await expect(cost.columns).toHaveCount(0);
    await expect(dashboard.option('cols')).toBeFocused();
    await dashboard.dotsChoice('none').click();
    await expect(cost.dots).toHaveCount(0);
    await dashboard.option('med').click();
    for (const part of [cost.median, cost.rolling]) await expect(part).toHaveCount(0);
    await expect(cost.band).toHaveCount(1);
    await dashboard.option('band').click();
    await expect(cost.band).toHaveCount(0);
    expect(stateOf(page)).toBe(`${state}&dw=dots:none,cols:off,med:off,band:off&roll=5,15`);

    // The kinds of marker the weeks have, in the catalogue's words.
    expect(await dashboard.kindOptions('Markers')).toEqual(['claude-code version 5', 'plugin:pantry version 1', 'Model and effort 2']);
    await expect(dashboard.seriesMarkers).toHaveCount(8);
    await dashboard.option('marker.claude_code_version').click();
    await expect(dashboard.seriesMarkers).toHaveCount(3);
    await expect(dashboard.seriesMarkerLabels.filter({ hasText: 'cook: claude-opus-4-5 high → claude-opus-5-5 medium, from ' })).toHaveCount(1);
    const marked = stateOf(page);
    // Every other kind of the catalogue's.
    const shown = /&mk=([^&]+)/.exec(marked)![1].split(',');
    expect(shown).toEqual(expect.arrayContaining(['model', 'plugin_pantry_version']));
    expect(shown).not.toContain('claude_code_version');

    await expect(dashboard.optionsPanel).toBeVisible();
    expect(await historyLength(page)).toBe(entries);
    expect(reads()).toHaveLength(1);

    // A heading's panel opened renders the card, which leaves the plot alone.
    await dashboard.optionsClose.click();
    await dashboard.series.evaluate((plot) => plot.querySelectorAll('*').forEach((node) => node.classList.add('kept')));
    await dashboard.measure('Cost').head.hover();
    await dashboard.measure('Cost').menu.click();
    await expect(dashboard.measurePane).toBeVisible();
    expect(await dashboard.series.evaluate((plot) => Array.from(plot.querySelectorAll('*')).every((node) => node.classList.contains('kept')))).toBe(true);

    await page.reload();
    await expect(dashboard.seriesPanels).toHaveCount(1);
    expect(stateOf(page)).toBe(marked);
    await expect(dashboard.optionsPanel).toHaveCount(0);
    await expect(cost.columns).toHaveCount(0);
    await expect(dashboard.seriesMarkers).toHaveCount(3);
    await dashboard.options.click();
    await dashboard.option('cols').click();
    expect(await drawn(cost.columns)).toBe(204);

    await dashboard.optionsClose.click();
    await dashboard.rowsPresentation.click();
    await expect(dashboard.options).toHaveAttribute('aria-disabled', 'true');
  });
});
