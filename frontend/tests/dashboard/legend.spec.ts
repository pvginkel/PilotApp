/**
 * The legend lights the color's values (F164.4), on the rows and on a series: a press on a label lights
 * its value and mutes the rest, in the chart too; on a muted one it lights that as well, on a lit one it
 * mutes it, on the last one lit it lights them all; no label is faint. While the pointer is over a label
 * the chart shows what lighting its value would do, until it leaves the legend. What is lit is the
 * address's `lit=`, in place of the entry, and asks nothing (F160.6); it comes back with a reload and goes
 * with the color. The rules' own spec is `lit-rules.spec.ts`. The figures are the tally's, on two projects
 * of the spec's own.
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
  const ids: string[] = [];
  for (const name of ['Recipes', 'Bikes']) ids.push(await projects.make({ name: makeUnique(name), members: [me.handle!] }));
  await collection.loadScenario('tally', { 'recipe-box': ids[0], 'bike-log': ids[1] });
  return { project: ids[0], chip: `c=project:${[...ids].sort().join(',')}` };
}

const historyLength = (page: Page) => page.evaluate(() => history.length);

/** The state the address names, its tab's id read off. */
const stateOf = (page: Page) => decodeURIComponent(new URL(page.url()).hash.replace(/^#dash\/[^/=]+\//, ''));

/** The labels lit while others are muted, by their hover's look, and by what they tell a screen reader. */
const lit = (dashboard: DashboardPage) =>
  dashboard.legendValues.evaluateAll((all) => ({
    look: all.filter((label) => label.classList.contains('on')).map((label) => label.childNodes[1].textContent),
    pressed: all.filter((label) => label.getAttribute('aria-pressed') === 'true').map((label) => label.childNodes[1].textContent),
  }));

const both = (...labels: string[]) => ({ look: labels, pressed: labels });

const CHAT = 'Project chat';
const RIDES = '#2 Tidy the ride notes';
const SPICES = '#2 Sort the spices';

test.describe('On the rows', () => {
  test('a press lights a value alone, another lights that as well, one on a lit value mutes it, and on the last lights all; in place of the entry, asking nothing', { tag: '@core' }, async ({
    page,
    people,
    projects,
    collection,
    shell,
    dashboard,
  }) => {
    const { project, chip } = await tally(people, projects, collection);
    const state = `t=all&by=project&m=cost.sum&${chip}&col=psession`;
    await shell.open(`${projectAddress(project)}${dashboardAddress(state)}`);
    await dashboard.settled();
    // The rides' project first, all of it the ride notes; then the spices and the chat.
    const bars = dashboard.rows.locator('rect.bseg');
    await expect(dashboard.legendValues).toHaveText([/^#2 Tidy the ride notes/, /^#2 Sort the spices/, /^Project chat/]);
    await expect(bars).toHaveCount(3);
    expect(await dashboard.strengths(bars)).toEqual([1, 1, 1]);
    expect(await lit(dashboard)).toEqual(both());
    const [entries, reads] = [await historyLength(page), dashboard.dashboardReads()];

    await dashboard.legendValue(SPICES).click();

    expect(await dashboard.strengths(bars)).toEqual([0.3, 1, 0.3]);
    expect(await lit(dashboard)).toEqual(both(SPICES));
    expect(stateOf(page)).toMatch(new RegExp(`^${state.replace(/[.?]/g, '\\$&')}&lit=[0-9a-f-]{36}$`));

    await dashboard.legendValue(CHAT).click();
    expect(await dashboard.strengths(bars)).toEqual([0.3, 1, 1]);
    expect(await lit(dashboard)).toEqual(both(SPICES, CHAT));

    await dashboard.legendValue(SPICES).click();
    expect(await dashboard.strengths(bars)).toEqual([0.3, 0.3, 1]);
    expect(await lit(dashboard)).toEqual(both(CHAT));

    await dashboard.legendValue(CHAT).click();
    expect(await dashboard.strengths(bars)).toEqual([1, 1, 1]);
    expect(await lit(dashboard)).toEqual(both());
    expect(stateOf(page)).toBe(state);

    expect(await historyLength(page)).toBe(entries);
    expect(reads()).toEqual([]);
  });

  test('over a label the chart and the legend show what lighting its value would do, going straight to the next label’s and back as the pointer leaves the legend; after a press, what was done', async ({
    page,
    people,
    projects,
    collection,
    shell,
    dashboard,
  }) => {
    const { project, chip } = await tally(people, projects, collection);
    await shell.open(`${projectAddress(project)}${dashboardAddress(`t=all&by=project&m=cost.sum&${chip}&col=psession`)}`);
    await dashboard.settled();
    const bars = dashboard.rows.locator('rect.bseg');
    await expect(bars).toHaveCount(3);
    const state = stateOf(page);

    await dashboard.legendValue(RIDES).hover();
    await expect.poll(() => dashboard.strengths(bars)).toEqual([1, 0.3, 0.3]);
    // Shown, not done: no label is pressed.
    expect(await lit(dashboard)).toEqual({ look: [RIDES], pressed: [] });
    await expect(dashboard.legendValue(RIDES)).toHaveAttribute('title', 'Light this one alone, the rest muted');

    // Every step of the way to the next label shows one value lit, the one or the other.
    await page.evaluate(() => {
      const seen: string[] = [];
      Object.assign(window, { seen });
      const legend = document.querySelector('[data-testid="dashboard.legend"]')!;
      new MutationObserver(() => seen.push(String(legend.querySelectorAll('.on').length))).observe(legend, { subtree: true, attributes: true, attributeFilter: ['class'] });
    });
    const to = (await dashboard.legendValue(SPICES).boundingBox())!;
    await page.mouse.move(to.x + to.width / 2, to.y + to.height / 2, { steps: 40 });
    await expect.poll(() => dashboard.strengths(bars)).toEqual([0.3, 1, 0.3]);
    expect(await page.evaluate(() => (window as unknown as { seen: string[] }).seen)).toEqual(['1']);

    await page.mouse.down();
    await page.mouse.up();
    expect(await lit(dashboard)).toEqual(both(SPICES));
    // Pressed again under the pointer that stands on it, all are lit, and shown so.
    await page.mouse.down();
    await page.mouse.up();
    await expect.poll(() => dashboard.strengths(bars)).toEqual([1, 1, 1]);
    expect(await lit(dashboard)).toEqual(both());

    await dashboard.legendValue(CHAT).hover();
    await expect.poll(() => dashboard.strengths(bars)).toEqual([0.3, 0.3, 1]);
    await dashboard.byHeading.hover();
    await expect.poll(() => dashboard.strengths(bars)).toEqual([1, 1, 1]);
    expect(stateOf(page)).toBe(state);
  });

  test('what is lit comes back with a reload, stays over another By, and goes with the color; the value of none lights as any other, and the values folded into one as one', async ({
    page,
    people,
    projects,
    collection,
    shell,
    dashboard,
  }) => {
    const { project, chip } = await tally(people, projects, collection);
    const state = `t=all&by=project&m=cost.sum&${chip}&col=errand`;
    await shell.open(`${projectAddress(project)}${dashboardAddress(state)}`);
    await dashboard.settled();
    await expect(dashboard.legendValues).toHaveCount(3);
    const none = dashboard.legendValue('(No Errand)');

    await none.click();
    expect(stateOf(page)).toBe(`${state}&lit=~`);
    const bars = dashboard.rows.locator('rect.bseg');
    expect(await dashboard.strengths(bars)).toEqual([0.3, 0.3, 1]);

    await page.reload();
    await expect(none).toHaveAttribute('aria-pressed', 'true');
    await expect.poll(() => dashboard.strengths(bars)).toEqual([0.3, 0.3, 1]);

    await dashboard.by.click();
    await dashboard.entry('by', 'Pilot session').pick.click();
    await expect(dashboard.byHeading).toHaveText('Pilot session');
    expect(stateOf(page)).toContain('&lit=~');
    await expect(none).toHaveAttribute('aria-pressed', 'true');

    await dashboard.color.click();
    await dashboard.entry('color', 'Source').pick.click();
    await expect(dashboard.legend.locator('.lbl')).toHaveText('Source, by Cost');
    expect(stateOf(page)).toMatch(/&col=source$/);
    expect(await lit(dashboard)).toEqual(both());
    expect(new Set(await dashboard.strengths(bars))).toEqual(new Set([1]));

    await dashboard.color.click();
    await dashboard.entry('color', 'Call').pick.click();
    const folded = dashboard.legendValue('other values');
    await folded.click();
    expect(stateOf(page)).toMatch(/&col=call&lit=…$/);
    const strong = await bars.evaluateAll((all) => all.filter((bar) => getComputedStyle(bar).opacity === '1').map((bar) => (bar as SVGRectElement).style.fill));
    expect(new Set(strong)).toEqual(new Set(['var(--series-other)']));
  });
});

test.describe('On a series', () => {
  test('a value muted has its columns and its points’ dots faint, a drag that zooms leaves it so, and no press asks anything', async ({
    page,
    people,
    projects,
    collection,
    shell,
    dashboard,
  }) => {
    const { project, chip } = await tally(people, projects, collection);
    const state = `t=all&by=pturn&p=order&m=cost.sum&m=r:overhead&${chip}&col=source`;
    await shell.open(`${projectAddress(project)}${dashboardAddress(state)}`);
    await dashboard.settled();
    await expect(dashboard.seriesPanels).toHaveCount(2);
    await expect(dashboard.legendValues).toHaveText([/^Pilot's jobs and runs/, /^Work items/, /^Pilot's chats/]);
    const { columns } = dashboard.seriesPanel(0);
    const { dots } = dashboard.seriesPanel(1);
    const faint = async () => [await dashboard.strengths(columns), await dashboard.strengths(dots)];
    const full = await faint();
    expect(full[0]).toEqual([1, 1, 1]);
    expect(full[1].every((strength) => strength === 0.9)).toBe(true);
    const reads = dashboard.dashboardReads();

    await dashboard.legendValues.first().click();

    expect((await faint())[0]).toEqual([1, 0.3, 0.3]);
    const others = await dots.evaluateAll((all) => all.map((path) => (path as SVGPathElement).style.fill !== 'var(--series-0)'));
    expect(others).toContain(true);
    expect((await faint())[1]).toEqual(others.map((other) => (other ? 0.3 : 0.9)));
    expect(stateOf(page)).toBe(`${state}&lit=pilot`);

    // Painted anew by a gesture, the marks stay as lit as they were.
    const surface = (await dashboard.seriesSurface.boundingBox())!;
    await page.mouse.move(surface.x + 10, surface.y + 60);
    await page.mouse.down();
    await page.mouse.move(surface.x + surface.width / 2, surface.y + 60, { steps: 4 });
    await page.mouse.up();
    await expect(dashboard.undoZoom).toBeVisible();
    const zoomed = await columns.evaluateAll((all) => all.map((path) => [(path as SVGPathElement).style.fill, getComputedStyle(path).opacity]));
    expect(zoomed.length).toBeGreaterThan(0);
    for (const [fill, opacity] of zoomed) expect(opacity).toBe(fill === 'var(--series-0)' ? '1' : '0.3');
    expect(reads()).toEqual([]);
  });
});
