/**
 * The legend lights the color's values (F164.4) on the real stack: what is lit is the address's `lit=`, in
 * place of the entry, and asks nothing (F160.6); it comes back with a reload, stays over another By and
 * goes with the color, and with the press that mutes the last value lit. What a press, and the pointer over
 * a label, draw is src/components/dashboard/legend.browser.test.tsx's, on the rows and on a series, and the
 * rules are src/lib/dashboard/lit.test.ts's. The figures are the tally's, on two projects of the spec's own.
 */

import type { Page } from '@playwright/test';
import { test, expect } from '../support/fixtures';
import type { Collection } from '../support/collection';
import { makeUnique } from '../support/helpers';
import { dashboardAddress } from '../support/page-objects/dashboard-page';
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

test('A press on a label lights its value and mutes the rest, in place of the entry, asking nothing; what is lit comes back with a reload, stays over another By and goes with the color, and a second press takes it off', { tag: ['@core', '@persist'] }, async ({
  page,
  people,
  projects,
  collection,
  shell,
  dashboard,
}) => {
  const { project, chip } = await tally(people, projects, collection);
  const rest = `m=cost.sum&${chip}`;
  const state = `t=all&by=project&${rest}&col=errand`;
  await shell.open(`${projectAddress(project)}${dashboardAddress(state)}`);
  await dashboard.settled();
  const bars = dashboard.rows.locator('rect.bseg');
  await expect(dashboard.legendValues).toHaveCount(3);
  await expect(bars).toHaveCount(3);
  expect(await dashboard.strengths(bars)).toEqual([1, 1, 1]);
  const [entries, reads] = [await historyLength(page), dashboard.dashboardReads()];
  const none = dashboard.legendValue('(No Errand)');

  await none.click();

  expect(await dashboard.strengths(bars)).toEqual([0.3, 0.3, 1]);
  await expect(none).toHaveAttribute('aria-pressed', 'true');
  expect(stateOf(page)).toBe(`${state}&lit=~`);
  expect(await historyLength(page)).toBe(entries);
  expect(reads()).toEqual([]);

  await page.reload();
  await expect(none).toHaveAttribute('aria-pressed', 'true');
  await expect.poll(() => dashboard.strengths(bars)).toEqual([0.3, 0.3, 1]);

  await dashboard.by.click();
  await dashboard.entry('by', 'Pilot turn').pick.click();
  await expect(dashboard.byHeading).toHaveText('Pilot turn');
  expect(stateOf(page)).toBe(`t=all&by=pturn&${rest}&col=errand&lit=~`);
  await expect(none).toHaveAttribute('aria-pressed', 'true');

  await dashboard.color.click();
  await dashboard.entry('color', 'Pilot session').pick.click();
  await expect(dashboard.legend.locator('.lbl')).toHaveText('Pilot session, by Cost');
  const colored = `t=all&by=pturn&${rest}&col=psession`;
  expect(stateOf(page)).toBe(colored);
  await expect(dashboard.legendValues.and(page.locator('[aria-pressed="true"]'))).toHaveCount(0);
  expect(new Set(await dashboard.strengths(bars))).toEqual(new Set([1]));

  const spices = dashboard.legendValue('#2 Sort the spices');
  await spices.click();
  await expect(spices).toHaveAttribute('aria-pressed', 'true');
  expect(stateOf(page)).toMatch(new RegExp(`^${colored.replace(/[.?]/g, '\\$&')}&lit=[0-9a-f-]{36}$`));
  await spices.click();
  await expect(spices).toHaveAttribute('aria-pressed', 'false');
  expect(stateOf(page)).toBe(colored);
});
