/**
 * What a change of the view asks (F160.6): each read is keyed by the parts of the state it is read of,
 * so that a row selected, a conversation opened in the drawer and a call selected in it ask no rows, no
 * series, no counts and no events again, the drawer's list or the conversation alone and nothing for a call;
 * a table draws the rows the view holds; a color or a sort asks the rows and not the quick filters' counts.
 * And what lets the drawer's item go lets the call selected in it go too, which the server takes beside a
 * conversation's item alone (F154.2): a drill, a step back up, another By, another presentation, another
 * grain and a chip removed each draw, none is refused, and the drawer lists the items of the view at hand.
 * The keys' own rules are src/lib/dashboard/state.test.ts's. The figures are the tally's (`TALLY`), on two
 * projects of the spec's own.
 */

import type { Page } from '@playwright/test';
import { apiPath } from '../support/api-routes';
import { test, expect } from '../support/fixtures';
import { TALLY, type Collection } from '../support/collection';
import { makeUnique } from '../support/helpers';
import { PageFetches } from '../support/network';
import { dashboardAddress } from '../support/page-objects/dashboard-page';
import type { People } from '../support/people';
import { projectAddress, type Projects } from '../support/projects';

/** The tally loaded on two projects of the person's: the first's id and name, the chip that keeps them, and the id of the scenario's first conversation. */
async function tally(people: People, projects: Projects, collection: Collection) {
  const me = await people.signIn();
  const name = makeUnique('Recipes');
  const project = await projects.make({ name, members: [me.handle!] });
  const beside = await projects.make({ name: makeUnique('Bikes'), members: [me.handle!] });
  const [{ id }] = await collection.loadScenario('tally', { 'recipe-box': project, 'bike-log': beside });
  return { project, name, chip: `c=project:${[project, beside].sort().join(',')}`, conversation: id };
}

/** The state the address names, its tab's id read off. */
const stateOf = (page: Page) => decodeURIComponent(new URL(page.url()).hash.replace(/^#dash\/[^/=]+\//, ''));

const ADDRESS = '/api/projects/ui/dashboard/address';
const ROWS = '/api/projects/ui/dashboard/rows';
const COUNTS = '/api/projects/ui/dashboard/counts/quick-filters';
const ITEMS = '/api/projects/ui/dashboard/items';
/** What the reader asks of `conversation`, one with a text the server cuts: its calls, its reading and its full texts. */
const readsOf = (conversation: string) => ['calls', 'reading', 'reading/texts'].map((part) => `/api/projects/ui/dashboard/conversations/${conversation}/${part}`);

/** The route of a read, as `dashboard.dashboardReads()` records it. */
const pathOf = (read: string) => read.split(' ')[0];

test('A selection asks the drawer’s own reads alone, over rows, a table, a series in order and one over time: its list for a row selected and its grain picked, the conversation once for one opened, a call selected and another', { tag: '@cache' }, async ({ page, people, projects, collection, shell, dashboard }) => {
  const { project, chip, conversation } = await tally(people, projects, collection);
  const drawer = [
    '&d=items&sel=~',
    '&d=items&sel=~&ig=conversation',
    `&d=items&sel=~&it=conversation,${conversation}`,
    `&d=items&sel=~&it=conversation,${conversation}&call=1`,
    `&d=items&sel=~&it=conversation,${conversation}&call=2`,
  ];
  const fetches = new PageFetches(page);
  await shell.open(`${projectAddress(project)}${dashboardAddress(`t=all&by=pturn&m=cost.sum&${chip}&col=model`)}`);
  const [calls, ...texts] = readsOf(conversation);
  // A table's list is the rows', and the conversation's calls are held from one opening to the next, its texts asked at each.
  for (const [presentation, lists, opened] of [
    ['', true, [calls, ...texts]],
    ['&p=table', false, texts],
    ['&p=order', true, texts],
    ['&p=time,day', true, texts],
  ] as const) {
    const state = `t=all&by=pturn${presentation}&m=cost.sum&${chip}&col=model`;
    if (presentation !== '') await dashboard.go(dashboardAddress(state));
    await expect(dashboard.drawer).toHaveCount(0);
    await expect(dashboard.card).toHaveAttribute('aria-busy', 'false');
    await dashboard.settled();
    await fetches.landed();
    const reads = dashboard.dashboardReads();

    for (const selected of drawer) {
      await dashboard.go(dashboardAddress(`${state}${selected}`));
      await expect(dashboard.card).toHaveAttribute('aria-busy', 'false');
      await expect.poll(() => reads().filter((read) => read.endsWith(selected))).toHaveLength(1);
      await fetches.landed();
    }

    // A state moved to from outside the page's own controls is read in the server's form; the conversation's reading names it.
    // The dev server mounts the drawer twice as it opens, its first read cancelled.
    const read = (path: string) => [...new Set(reads().filter((each) => pathOf(each) === path))];
    expect(new Set(reads().map(pathOf)), presentation).toEqual(new Set([ADDRESS, ...(lists ? [ITEMS] : []), ...opened]));
    expect(read(ADDRESS)).toHaveLength(drawer.length);
    const list = `${ITEMS} t=all&by=pturn${presentation}&m=cost.sum&${chip}`;
    expect(read(ITEMS)).toEqual(lists ? [`${list}&sel=~`, `${list}&sel=~&ig=conversation`] : []);
    for (const path of opened) expect(read(path)).toHaveLength(1);
    await expect(dashboard.banner).toHaveCount(0);
  }
});

test.describe('A change of the view', () => {
  test('to a table and back draws the rows it holds, asking none again; a color and a sort ask the rows, and no count', { tag: '@cache' }, async ({ page, people, projects, collection, shell, dashboard }) => {
    const { project, chip } = await tally(people, projects, collection);
    const state = `t=all&by=call&m=cost.sum&m=calls.count&${chip}&col=none`;
    const fetches = new PageFetches(page);
    await shell.open(`${projectAddress(project)}${dashboardAddress(state)}`);
    await dashboard.settled();
    await fetches.landed();
    const reads = dashboard.dashboardReads();
    const figures = () => reads().filter((read) => [ROWS, COUNTS].map(apiPath).includes(pathOf(read)));

    await dashboard.tablePresentation.click();
    await expect(dashboard.tableRows).toHaveCount(TALLY.calls);
    await expect(dashboard.card).toHaveAttribute('aria-busy', 'false');
    await dashboard.rowsPresentation.click();
    await expect(dashboard.rows).toHaveCount(TALLY.calls);
    await expect(dashboard.card).toHaveAttribute('aria-busy', 'false');
    await fetches.landed();
    expect(figures()).toEqual([]);

    await dashboard.color.click();
    await dashboard.entry('color', 'Model').pick.click();
    await expect(dashboard.legend.locator('.lbl')).toHaveText('Model, by Cost');
    await dashboard.measure('Calls').sort.click();
    await expect(dashboard.measure('Calls').arrow).toBeVisible();
    await fetches.landed();
    expect(figures()).toEqual([`${ROWS} ${state.replace('col=none', 'col=model')}`, `${ROWS} ${state.replace('col=none', 'col=model')}&o=desc,calls.count`]);
  });

  test('from a call read in the drawer lets the call go with its item, and is refused nowhere: a drill, a step back up, another By, another presentation, another grain, a chip removed; the drawer’s list follows the view', { tag: '@wire' }, async ({
    page,
    people,
    projects,
    collection,
    shell,
    dashboard,
  }) => {
    const { project, name, chip, conversation } = await tally(people, projects, collection);
    const reader = `&d=items&it=conversation,${conversation}&call=1`;
    const rows = `t=all&by=project&m=cost.sum&${chip}&c=!source:standalone&col=none`;
    const overTime = rows.replace('&m=', '&p=time,day&m=');
    const drilled = rows.replace('by=project', 'by=pturn').replace(`&${chip}`, `&dr=project:${project}@project&${chip}`);
    await shell.open(`${projectAddress(project)}${dashboardAddress(`${rows}${reader}`)}`);
    await expect(dashboard.rows).toHaveCount(2);

    /** The view at `from` with the reader on a call, then `move`, whose view is drawn at `to` with neither the item nor the call. */
    const moved = async (from: string, move: () => Promise<void>, to: RegExp) => {
      await dashboard.go(dashboardAddress(`${from}${reader}`));
      await expect(dashboard.card).toHaveAttribute('aria-busy', 'false');
      await move();
      await expect.poll(() => stateOf(page)).toMatch(to);
      expect(stateOf(page)).not.toMatch(/&(it|call)=/);
      expect(stateOf(page)).toContain('&d=items');
      await expect(dashboard.card).toHaveAttribute('aria-busy', 'false');
      await expect(dashboard.banner).toHaveCount(0);
    };

    await moved(rows, () => dashboard.row(name).click(), /&by=errand&.*&dr=project:/);
    await moved(drilled, () => dashboard.pathSegments.first().click(), /&by=project&m=/);
    await moved(
      rows,
      async () => {
        await dashboard.by.click();
        await dashboard.entry('by', 'Model').pick.click();
      },
      /&by=model&/,
    );
    // The list follows the view.
    await expect(dashboard.drawerTitle).toHaveText('Items of Model All');
    await expect(dashboard.drawerNames).toHaveCount(4);
    await moved(rows, () => dashboard.tablePresentation.click(), /&p=table&/);
    await expect(dashboard.tableRows).toHaveCount(2);
    await moved(rows, () => dashboard.timePresentation.click(), /&p=time,qweek&/);
    await expect(dashboard.seriesPanels).toHaveCount(1);
    await moved(overTime, () => dashboard.grain('Hour').click(), /&p=time,hod&/);
    await expect(dashboard.seriesPanels).toHaveCount(1);
    await expect(dashboard.drawerTitle).toHaveText('Items of Hour of day All');
    await moved(rows, () => dashboard.chips.last().getByTestId('dashboard.chip.remove').click(), /^(?!.*source).*$/);
    await expect(dashboard.chips).toHaveCount(1);
    await expect(dashboard.rows).toHaveCount(2);
  });
});
