/**
 * The reader (F165.2 to F165.4), a conversation read in the drawer in place of its list: opened from a
 * conversation's item, from a call's, from a row by Call and from a Call's dot in a series, at the call
 * where there is one, each in place of the entry, the transcript's sign after the name of every such row.
 * Its head leads back to the list and closes the drawer, says its facts, and names the conversation that
 * started a sub-agent's. Its rail has a line a call under the days and the long waits, steps through them
 * by the keys and gives way in a narrow drawer; a call's bar stays in sight while it is read. It says in
 * words that a transcript is gone or refused, the calls standing, and that it stops short of the end. It is
 * kept current on the walk's event, and a tab come back to and a reload find it where it was read. What it
 * says of a call is `reader-rules.spec.ts`'s. The figures are the tally's, on two projects of the spec's own.
 */

import type { Page } from '@playwright/test';
import type { components } from '@/lib/api/generated/types';
import { test, expect } from '../support/fixtures';
import type { Collection } from '../support/collection';
import { NONE_LEFT } from '../support/dashboard-bounds';
import { dragLine } from '../support/drag-line';
import { expectConsoleError, makeUnique } from '../support/helpers';
import { waitForSseEvent } from '../support/helpers/test-events';
import { PageFetches, slowNetwork } from '../support/network';
import { dashboardAddress, type DashboardPage } from '../support/page-objects/dashboard-page';
import type { People } from '../support/people';
import { projectAddress, type Projects } from '../support/projects';
import { setDesktopViewport } from '../support/screen';

type Series = components['schemas']['SeriesResponseSchema.7edbcdf'];

/** The tally loaded on two projects of the person's: their handle, the first's id, the chip that keeps them, and its transcripts, the work item's first and its sub-agent's after it. */
async function tally(people: People, projects: Projects, collection: Collection) {
  const me = await people.signIn();
  const ids: string[] = [];
  for (const name of ['Recipes', 'Bikes']) ids.push(await projects.make({ name: makeUnique(name), members: [me.handle!] }));
  const [spices, jars, chat, rides] = await collection.loadScenario('tally', { 'recipe-box': ids[0], 'bike-log': ids[1] });
  return { handle: me.handle!, project: ids[0], chip: `c=project:${[...ids].sort().join(',')}`, spices, jars, chat, rides };
}

const historyLength = (page: Page) => page.evaluate(() => history.length);

/** The state the address names, its tab's id read off. */
const stateOf = (page: Page) => decodeURIComponent(new URL(page.url()).hash.replace(/^#dash\/[^/=]+\//, ''));

/** What the address says after `state`, which it opens on. */
function after(page: Page, state: string): string {
  const now = stateOf(page);
  expect(now.slice(0, state.length)).toBe(state);
  return now.slice(state.length);
}

/** The tally's conversations. */
const SPICES = 'Sort the spices';
const JARS = 'Explore · Find where the jars are counted';
const CHAT = 'Project chat';
const RIDES = 'Tidy the ride notes';

/** What the reader asks of `conversation`, one with a text the server cuts: its calls, its reading and its full texts. */
const readsOf = (conversation: string) => ['calls', 'reading', 'reading/texts'].map((part) => `/api/dashboard/conversations/${conversation}/${part}`);
const paths = (reads: readonly string[]) => [...new Set(reads.map((read) => read.split(' ')[0]))].sort();

/** The view of every conversation of the tally's, the drawer open on them. */
const listing = (chip: string) => `t=all&by=project&m=cost.sum&${chip}&col=none&d=items`;

test.describe('A conversation', () => {
  test('is read whole from its row in the list, its head and its facts, its calls on the rail and each under its bar; the way back finds the list where it was, and nothing but the conversation is asked', { tag: '@core' }, async ({
    page,
    people,
    projects,
    collection,
    shell,
    dashboard,
  }) => {
    await setDesktopViewport(page, { width: 1600, height: 420 });
    const { project, chip, spices } = await tally(people, projects, collection);
    // The view holds one of its calls alone, the reader them all.
    const state = `${listing(chip).replace('&col', '&c=miss_cause:compaction&col')}&ig=conversation`;
    const fetches = new PageFetches(page);
    await shell.open(`${projectAddress(project)}${dashboardAddress(state)}`);
    await dashboard.settled();
    await expect(dashboard.drawerNames).toHaveText([SPICES]);
    await expect(dashboard.transcriptSign(dashboard.drawerItem(SPICES))).toBeVisible();
    expect(await dashboard.drawerColumn('Calls')).toEqual(['1']);
    await fetches.landed();
    const [entries, reads, { reader }] = [await historyLength(page), dashboard.dashboardReads(), dashboard];

    await dashboard.drawerItem(SPICES).click();

    await expect(reader.title).toHaveText(SPICES);
    await expect(reader.facts).toHaveText(/^7 calls · \$0\.85 · \w{3} \d{1,2} \w{3} \d{2}:\d{2} → (.* )?\d{2}:\d{2} · 1 h 6 min · opus-4-5 high$/);
    await expect(reader.startedBy).toHaveCount(0);
    await expect(reader.unread).toHaveCount(0);
    await expect(reader.stopped).toHaveCount(0);
    await expect(reader.lines).toHaveCount(7);
    await expect(reader.bars).toHaveCount(7);
    expect(await reader.selected()).toEqual({ lines: [], bars: [] });
    expect(stateOf(page)).toBe(`${state}&it=conversation,${spices.id}`);
    await expect(dashboard.drawerList).toHaveCount(0);

    // The rail: the time, what the call did, its signs and its cost; the day, and the wait of more than an hour.
    await expect(reader.line('Call 1')).toHaveText(/^\d{2}:\d{2}Read list\.md\$0\.22$/);
    await expect(reader.days.first()).toHaveText(/^\w{3} \d{1,2} \w{3}$/);
    await expect(reader.waits).toHaveText(['1 h 3 min']);
    expect(await reader.signs(reader.line('Call 4'))).toEqual(['Compaction', 'Cache miss']);
    expect(await reader.signs(reader.line('Call 6'))).toEqual(['Cache miss', 'Wait past the cache\'s lifetime']);

    // The bars: the two times never overlap, and what went wrong with its detail; the wait's line says the wait.
    await expect(reader.figures(reader.bar('Call 1'))).toHaveText(['Cost $0.22', 'Took 13s', 'Context 22k', 'Output 280']);
    await expect(reader.figures(reader.bar('Call 6'))).toHaveText(['Cost $0.24', 'Took 13s', 'Waited 1h 03m', 'Context 24k', 'Output 300']);
    expect(await reader.wrongs(reader.bar('Call 4'))).toEqual(['Compaction: auto', 'Cache miss: $0.25, compaction']);
    expect(await reader.wrongs(reader.bar('Call 6'))).toEqual(['Cache miss: $0.24, ttl']);
    // After midnight the wait may run over it, its line then saying the day too.
    await expect(reader.gaps.last()).toHaveText(/1 h 3 min wait, past the cache’s lifetime$/);

    await reader.back.click();
    await expect(dashboard.drawerNames).toHaveText([SPICES]);
    expect(stateOf(page)).toBe(state);
    await fetches.landed();
    await expect.poll(() => paths(reads())).toEqual(readsOf(spices.id));
    expect(await historyLength(page)).toBe(entries);

    await dashboard.drawerItem(SPICES).getByRole('button').focus();
    await page.keyboard.press('Enter');
    await expect(reader.title).toHaveText(SPICES);
    await page.keyboard.press('Escape');
    await expect(dashboard.drawer).toHaveCount(0);
    await expect(dashboard.banner).toHaveCount(0);
  });

  test('is read at a call from the call’s row in the list, its line and its bar marked and in sight, and named before its reading has come', async ({ page, people, projects, collection, shell, dashboard }) => {
    await setDesktopViewport(page, { width: 1600, height: 420 });
    const { project, chip } = await tally(people, projects, collection);
    const state = `${listing(chip)}&ig=call`;
    await shell.open(`${projectAddress(project)}${dashboardAddress(state)}`);
    await expect(dashboard.drawerItems).toHaveCount(16);
    await expect(dashboard.transcriptSign(dashboard.drawerList)).toHaveCount(16);
    const at = (await dashboard.drawerColumn('Conversation')).lastIndexOf(SPICES);
    await expect(dashboard.drawerNames.nth(at)).toHaveText('Call 7');
    const call = await dashboard.drawerItems.nth(at).getAttribute('data-key');

    await dashboard.drawerItems.nth(at).click();

    const { reader } = dashboard;
    await expect(reader.title).toHaveText(SPICES);
    await expect(reader.bars).toHaveCount(7);
    expect(await reader.selected()).toEqual({ lines: ['Call 7'], bars: ['Call 7'] });
    expect(await reader.inSight(reader.line('Call 7'))).toBe(true);
    expect(await reader.inSight(reader.bar('Call 7'))).toBe(true);
    expect(after(page, state)).toMatch(new RegExp(`^&it=conversation,[0-9a-f-]+&call=${call}$`));
    await reader.back.click();
    await expect(dashboard.drawerItems).toHaveCount(16);
    expect(stateOf(page)).toBe(state);
  });

  test('is read at a call from its row by Call, which carries the transcript’s sign at rest and under the pointer; a row of any other By carries none and drills', async ({ page, people, projects, collection, shell, dashboard }) => {
    const { project, chip, rides } = await tally(people, projects, collection);
    const state = `t=all&by=call&m=cost.sum&${chip}&col=none`;
    const fetches = new PageFetches(page);
    await shell.open(`${projectAddress(project)}${dashboardAddress(state)}`);
    await dashboard.settled();
    await expect(dashboard.rows).toHaveCount(16);
    await expect(dashboard.transcriptSign(dashboard.rowsChart)).toHaveCount(16);
    await fetches.landed();
    const [entries, reads] = [await historyLength(page), dashboard.dashboardReads()];
    // The dearest call, the first of the ride notes'.
    const row = dashboard.rows.first();
    await row.hover();
    await expect(dashboard.transcriptSign(row)).toHaveCount(1);
    const call = await row.getAttribute('data-key');

    await row.getByTestId('dashboard.row.value').click();

    const { reader } = dashboard;
    await expect(reader.title).toHaveText(RIDES);
    expect(await reader.selected()).toEqual({ lines: ['Call 1'], bars: ['Call 1'] });
    await expect(dashboard.tip).toBeHidden();
    expect(after(page, state)).toMatch(new RegExp(`^&d=items&sel=${call}&it=conversation,[0-9a-f-]+&call=${call}$`));
    await fetches.landed();
    await expect.poll(() => paths(reads())).toEqual(readsOf(rides.id));
    expect(await historyLength(page)).toBe(entries);
    // Behind it stand the items of the row, whose name the press has told the page: the list alone is asked.
    await reader.back.click();
    await expect(dashboard.drawerTitle).toHaveText('Items of Call Call 1');
    await fetches.landed();
    await expect.poll(() => paths(reads())).toEqual([...readsOf(rides.id), '/api/dashboard/items']);

    await row.focus();
    await page.keyboard.press('Enter');
    await expect(reader.title).toHaveText(RIDES);

    await dashboard.go(dashboardAddress(state.replace('by=call', 'by=conversation')));
    await expect(dashboard.rows).toHaveCount(4);
    await expect(dashboard.transcriptSign(dashboard.rowsChart)).toHaveCount(0);
    await dashboard.row(JARS).click();
    await expect(dashboard.pathValues).toHaveText([JARS]);
  });

  test('of a sub-agent’s names the one that started it, a press on which reads that one at the call that did', async ({ page, people, projects, collection, shell, dashboard }) => {
    const { project, chip, spices, jars } = await tally(people, projects, collection);
    // Opened by a link.
    await shell.open(`${projectAddress(project)}${dashboardAddress(`${listing(chip)}&it=conversation,${jars.id}`)}`);
    const { reader } = dashboard;
    await expect(reader.title).toHaveText(JARS);
    await expect(reader.startedBy).toHaveText(`Started by ${SPICES}`);
    const entries = await historyLength(page);

    await reader.startedBy.getByRole('button').click();

    await expect(reader.title).toHaveText(SPICES);
    await expect(reader.startedBy).toHaveCount(0);
    await expect(reader.bars).toHaveCount(7);
    expect(await reader.selected()).toEqual({ lines: ['Call 2'], bars: ['Call 2'] });
    expect(stateOf(page)).toMatch(new RegExp(`&it=conversation,${spices.id}&call=\\d+$`));
    expect(await historyLength(page)).toBe(entries);
    await reader.back.click();
    await expect(dashboard.drawerNames).toHaveText([SPICES, JARS, CHAT, RIDES]);
  });
});

test('A Call’s dot in a series reads the call’s conversation at it, asked since the dot does not say it, a refusal in the banner with its Retry and a move made meanwhile letting it go; behind it stand the items of its point', async ({
  page,
  backendUrl,
  people,
  projects,
  collection,
  shell,
  dashboard,
  dashboardBounds,
}) => {
  await setDesktopViewport(page, { width: 1280, height: 900 });
  const { project, chip } = await tally(people, projects, collection);
  // The events of a call: two of the tally's hold two each.
  const state = `t=all&by=project&p=time,qweek&m=events.mean.call&${chip}&col=none`;
  const fetches = new PageFetches(page);
  await shell.open(`${projectAddress(project)}${dashboardAddress(state)}`);
  await dashboard.settled();
  await expect(dashboard.seriesPanels).toHaveCount(1);
  const response = await page.request.get(`${backendUrl}/api/dashboard/series`, { params: { state } });
  expect(response.status(), await response.text()).toBe(200);
  const { measures, points } = (await response.json()) as Series;
  expect(points).toHaveLength(1);
  const dots = measures[0].dots!;
  expect(dots.map(({ label, value, next }) => [label, value, next])).toEqual([
    ['Call 4', 2, null],
    ['Call 6', 2, null],
  ]);
  await fetches.landed();
  const [entries, reads] = [await historyLength(page), dashboard.dashboardReads()];
  const surface = (await dashboard.seriesSurface.boundingBox())!;
  const scale = await dashboard.seriesPanel(0).scale.evaluateAll((texts) => texts.map((text) => Number(text.getAttribute('y')) - 4));
  const spot = [surface.x + surface.width * (0.12 + 0.76 * 0.75), (await dashboard.series.boundingBox())!.y + scale.at(-1)!] as const;
  await page.mouse.move(...spot);
  await expect(dashboard.tipHeads.last()).toHaveText(/^Call 6 — /);
  expect((await dashboard.tipLines()).at(-1)).toBe('A click reads its conversation, at this call');

  // A move made while the call is asked for lets the opening go.
  const restore = await slowNetwork(page, 500);
  await page.mouse.click(...spot);
  await expect(dashboard.card).toHaveAttribute('aria-busy', 'true');
  await dashboard.items.click();
  await expect(dashboard.card).toHaveAttribute('aria-busy', 'false');
  await restore();
  await expect(dashboard.drawerTitle).toHaveText('Items of Quota week All');
  await expect(dashboard.drawerItems).not.toHaveCount(0);
  await dashboard.drawerClose.click();
  expect(stateOf(page)).toBe(state);

  await expectConsoleError(page, /409/);
  await dashboardBounds.set({ timeout_seconds: NONE_LEFT });
  await page.mouse.click(...spot);
  await expect(dashboard.bannerText).toContainText('time');
  await expect(dashboard.drawer).toHaveCount(0);
  await dashboardBounds.set({});
  await dashboard.retry.click();

  const { reader } = dashboard;
  await expect(reader.title).toHaveText(SPICES);
  await expect(dashboard.banner).toHaveCount(0);
  await expect(reader.bars).toHaveCount(7);
  expect(await reader.selected()).toEqual({ lines: ['Call 6'], bars: ['Call 6'] });
  expect(after(page, `${state}&d=items&sel=${String(points[0].key)}`)).toMatch(new RegExp(`^&it=conversation,[0-9a-f-]+&call=${String(dots[1].key)}$`));
  await fetches.landed();
  await expect.poll(() => paths(reads())).toEqual([expect.stringMatching(/\/calls$/), expect.stringMatching(/\/reading$/), expect.stringMatching(/\/reading\/texts$/), '/api/dashboard/items']);
  expect(await historyLength(page)).toBe(entries);
  await reader.back.click();
  await expect(dashboard.drawerTitle).toHaveText(/^Items of Quota week (\d+|of \d+ \w+)$/);
  await expect(dashboard.drawerCount).toHaveText('16 calls in 4 conversations');
});

test('Back from a conversation read by a Call’s dot in order, the items are those of its point, named with nothing looked up', async ({ page, people, projects, collection, shell, dashboard }) => {
  await setDesktopViewport(page, { width: 1280, height: 900 });
  const { project, chip } = await tally(people, projects, collection);
  // The two calls that hold two events each are both one session's, the one point there is, their dots at the top of it.
  await shell.open(`${projectAddress(project)}${dashboardAddress(`t=all&by=psession&p=order&m=events.mean.call&${chip}&col=none`)}`);
  await dashboard.settled();
  const surface = (await dashboard.seriesSurface.boundingBox())!;
  const scale = await dashboard.seriesPanel(0).scale.evaluateAll((texts) => texts.map((text) => Number(text.getAttribute('y')) - 4));
  await page.mouse.move(surface.x + surface.width * (0.12 + 0.76 * 0.75), (await dashboard.series.boundingBox())!.y + scale.at(-1)!);
  await expect(dashboard.tipHeads.last()).toHaveText(/^Call 6 — /);
  await page.mouse.down();
  await page.mouse.up();
  const { reader } = dashboard;
  await expect(reader.title).toHaveText(SPICES);
  const reads = dashboard.dashboardReads();

  await reader.back.click();

  await expect(dashboard.drawerTitle).toHaveText('Items of Pilot session, in the order created #2 Sort the spices');
  await expect(dashboard.drawerItems).not.toHaveCount(0);
  expect(reads().filter((read) => read.startsWith('/api/dashboard/values'))).toEqual([]);
});

test.describe('The rail', () => {
  /** The reader open on the tally's first conversation, in a window too low for its calls. */
  async function opened({ page, people, projects, collection, shell, dashboard }: { page: Page; people: People; projects: Projects; collection: Collection; shell: { open: (address: string) => Promise<void> }; dashboard: DashboardPage }, more = '') {
    await setDesktopViewport(page, { width: 1600, height: 300 });
    const loaded = await tally(people, projects, collection);
    const state = `${listing(loaded.chip)}&it=conversation,${loaded.spices.id}${more}`;
    await shell.open(`${projectAddress(loaded.project)}${dashboardAddress(state)}`);
    await expect(dashboard.reader.bars).toHaveCount(7);
    await expect(dashboard.reader.title).toHaveText(SPICES);
    return { ...loaded, state };
  }

  /** The bar of the call `name`, as it stands from the conversation's top, the day and the wait before it over it, in whole pixels. */
  const fromTop = (dashboard: DashboardPage, name: string) =>
    dashboard.reader.bar(name).evaluate((bar) => {
      const section = bar.closest('section')!;
      const before = section.previousElementSibling!;
      const start = before.matches('section') ? section : before;
      return Math.trunc(start.getBoundingClientRect().top - bar.closest('.rd-conversation')!.getBoundingClientRect().top);
    });

  test('selects a call by a press on its line and steps through them by the up and down keys, Home and End, in place of the entry and asking nothing: the conversation goes to it and its line stays in sight', async ({ page, people, projects, collection, shell, dashboard }) => {
    const { state } = await opened({ page, people, projects, collection, shell, dashboard });
    const { reader } = dashboard;
    const fetches = new PageFetches(page);
    await fetches.landed();
    const [entries, reads] = [await historyLength(page), dashboard.dashboardReads()];

    await reader.line('Call 3').click();
    expect(await reader.selected()).toEqual({ lines: ['Call 3'], bars: ['Call 3'] });
    expect(await fromTop(dashboard, 'Call 3')).toBeCloseTo(0);
    await page.keyboard.press('ArrowDown');
    expect((await reader.selected()).bars).toEqual(['Call 4']);
    expect(await fromTop(dashboard, 'Call 4')).toBeCloseTo(0);
    await page.keyboard.press('ArrowUp');
    await page.keyboard.press('ArrowUp');
    expect((await reader.selected()).lines).toEqual(['Call 2']);
    await page.keyboard.press('End');
    await page.keyboard.press('ArrowDown');
    expect(await reader.selected()).toEqual({ lines: ['Call 7'], bars: ['Call 7'] });
    expect(await reader.inSight(reader.line('Call 7'))).toBe(true);
    expect(await reader.inSight(reader.bar('Call 7'))).toBe(true);
    await page.keyboard.press('Home');
    await page.keyboard.press('ArrowUp');
    expect((await reader.selected()).bars).toEqual(['Call 1']);
    expect(await reader.scrollTop()).toBe(0);
    expect(await reader.inSight(reader.line('Call 1'))).toBe(true);

    expect(after(page, state)).toMatch(/^&call=\d+$/);
    expect(await historyLength(page)).toBe(entries);
    expect(reads()).toEqual([]);
  });

  test('starts its steps at the call read where none is selected, and follows the conversation as it is scrolled; a day stays in sight over its calls, and a bar over its own', async ({ page, people, projects, collection, shell, dashboard }) => {
    await opened({ page, people, projects, collection, shell, dashboard });
    const { reader } = dashboard;
    expect(await reader.inSight(reader.line('Call 1'))).toBe(true);
    await reader.conversation.hover();
    const [fourth, day] = [await fromTop(dashboard, 'Call 4'), (await reader.days.first().boundingBox())!];
    await page.mouse.wheel(0, fourth + 10);
    await expect.poll(() => reader.scrollTop()).toBeCloseTo(fourth + 10, 0);

    // The call read has gone 10 px past the top, its bar with it to the end of its section.
    await expect.poll(() => reader.inSight(reader.line('Call 4'))).toBe(true);
    expect((await reader.days.first().boundingBox())!.y).toBeCloseTo(day.y, 0);
    await expect(reader.bar('Call 4')).toHaveCSS('position', 'sticky');
    await reader.rail.focus();
    await page.keyboard.press('ArrowDown');
    expect((await reader.selected()).lines).toEqual(['Call 4']);
  });

  test('gives way to the conversation in a drawer near its least width', async ({ page, people, projects, collection, shell, dashboard }) => {
    await opened({ page, people, projects, collection, shell, dashboard });
    const { reader } = dashboard;
    await expect(reader.rail).toBeVisible();
    await dragLine(page, dashboard.drawerDivider, 330);
    await expect(dashboard.drawerDivider).toHaveAttribute('aria-valuenow', '470');
    await expect(reader.rail).toBeVisible();
    await dragLine(page, dashboard.drawerDivider, 20);
    await expect(dashboard.drawerDivider).toHaveAttribute('aria-valuenow', '450');
    await expect(reader.rail).toBeHidden();
    await expect(reader.bar('Call 1')).toBeVisible();
  });

  test('goes to a call at 110 % too', async ({ page, people, projects, collection, shell, dashboard }) => {
    await page.addInitScript(() => localStorage.setItem('pilot', JSON.stringify({ ...JSON.parse(localStorage.getItem('pilot') ?? '{}'), size: 4 })));
    await opened({ page, people, projects, collection, shell, dashboard });
    await dashboard.reader.line('Call 4').click();
    expect(Math.abs(await fromTop(dashboard, 'Call 4'))).toBeLessThanOrEqual(1);
  });

  test('and the conversation come back where they were read after another tab and a reload, a call selected; the walk’s event reads both again in place', async ({ page, people, projects, collection, shell, dashboard, deploymentSse }) => {
    const { spices, handle } = await opened({ page, people, projects, collection, shell, dashboard });
    await deploymentSse.ensureConnected();
    const { reader } = dashboard;
    await reader.line('Call 6').click();
    await reader.conversation.evaluate((box) => (box.scrollTop = 40));
    await expect.poll(() => dashboard.keptScroll('t1')).toMatchObject({ drawer: 40 });

    await dashboard.newView.click();
    await dashboard.lineTabs.first().click();
    await expect(reader.bars).toHaveCount(7);
    expect(await reader.scrollTop()).toBe(40);
    expect((await reader.selected()).bars).toEqual(['Call 6']);
    await page.reload();
    await expect(reader.bars).toHaveCount(7);
    await expect.poll(() => reader.scrollTop()).toBe(40);
    expect(await reader.selected()).toEqual({ lines: ['Call 6'], bars: ['Call 6'] });

    await deploymentSse.ensureConnected();
    const fetches = new PageFetches(page);
    await fetches.landed();
    // What the walk brings: the transcript has gone from the home since.
    await collection.gone(spices);
    const [another, one] = [await projects.make({ name: makeUnique('Pantry'), members: [handle] }), await projects.make({ name: makeUnique('Rides'), members: [handle] })];
    await collection.loadScenario('tally', { 'recipe-box': another, 'bike-log': one });
    const reads = dashboard.dashboardReads();
    expect((await collection.walk()).announced).toBe(true);
    await waitForSseEvent(page, { streamId: 'collection_changed', phase: 'message', event: 'collection_changed' });
    await expect(reader.unread).toBeVisible();
    await fetches.landed();
    expect(paths(reads())).toEqual(expect.arrayContaining(readsOf(spices.id)));
    expect(await reader.scrollTop()).toBe(40);
    expect((await reader.selected()).lines).toEqual(['Call 6']);
    // It is the reader's place again: a call selected goes to its bar.
    await reader.rail.focus();
    await page.keyboard.press('ArrowUp');
    expect((await reader.selected()).bars).toEqual(['Call 5']);
    expect(await reader.inSight(reader.bar('Call 5'))).toBe(true);
  });
});

test.describe('A conversation that cannot be read whole', () => {
  test('says that its transcript is gone, or why the collector refused it, its name, its rail and its bars standing', async ({ people, projects, collection, shell, dashboard }) => {
    const { project, chip, spices, jars, chat } = await tally(people, projects, collection);
    await collection.gone(jars);
    const { reader } = dashboard;
    await shell.open(`${projectAddress(project)}${dashboardAddress(`${listing(chip)}&it=conversation,${jars.id}`)}`);
    await expect(reader.unread).toHaveText(/^The transcript is gone from the collector’s home/);
    await expect(reader.title).toHaveText(JARS);
    await expect(reader.startedBy).toHaveText(`Started by ${SPICES}`);
    await expect(reader.lines).toHaveCount(3);
    await expect(reader.figures(reader.bar('Call 1')).first()).toHaveText('Cost $0.01');
    // No text stands for one that is not read, and the rail says what the labeller does.
    await expect(reader.did).toHaveText(['Look', 'Look', 'Muse']);
    await expect(reader.absent).toHaveCount(0);

    await collection.refuse();
    await dashboard.go(dashboardAddress(`${listing(chip)}&it=conversation,${chat.id}`));
    await expect(reader.title).toHaveText(CHAT);
    await expect(reader.unread).toHaveText('The texts cannot be read: the collector serves readings of versions 2 to 2, and Pilot reads version 1.');
    await expect(reader.bars).toHaveCount(3);
    await expect(dashboard.banner).toHaveCount(0);

    // Opened again it is asked again.
    await collection.refuse(false);
    await dashboard.go(dashboardAddress(`${listing(chip)}&it=conversation,${spices.id}`));
    await expect(reader.title).toHaveText(SPICES);
    await expect(reader.unread).toHaveCount(0);
    await dashboard.go(dashboardAddress(`${listing(chip)}&it=conversation,${chat.id}`));
    await expect(reader.title).toHaveText(CHAT);
    await expect(reader.unread).toHaveCount(0);
  });

  test('says where the reader stops short of its end', async ({ people, projects, collection, shell, dashboard, dashboardBounds }) => {
    const { project, chip, spices } = await tally(people, projects, collection);
    await dashboardBounds.set({ calls: 3 });
    await shell.open(`${projectAddress(project)}${dashboardAddress(`${listing(chip)}&it=conversation,${spices.id}`)}`);
    const { reader } = dashboard;
    await expect(reader.stopped).toHaveText('Only the first 3 of its 7 calls are shown');
    await expect(reader.facts).toHaveText(/^7 calls · \$0\.31 in the first 3 · /);
    await expect(reader.lines).toHaveCount(3);
    await expect(reader.bars).toHaveCount(3);
  });

  test('stands in the banner with its Retry where its calls are refused, the drawer saying so', async ({ page, people, projects, collection, shell, dashboard, dashboardBounds }) => {
    const { project, chip } = await tally(people, projects, collection);
    await shell.open(`${projectAddress(project)}${dashboardAddress(listing(chip))}`);
    await expect(dashboard.drawerNames).toHaveCount(4);
    await dashboard.settled();
    await expectConsoleError(page, /409/);
    await dashboardBounds.set({ timeout_seconds: NONE_LEFT });
    await dashboard.drawerItem(SPICES).click();
    const { reader } = dashboard;
    await expect(reader.facts).toHaveText('The calls did not load');
    // The list said its name.
    await expect(reader.title).toHaveText(SPICES);
    await expect(dashboard.bannerText).toContainText('time');

    await dashboardBounds.set({});
    await dashboard.retry.click();
    await expect(reader.bars).toHaveCount(7);
    await expect(dashboard.banner).toHaveCount(0);
  });
});
