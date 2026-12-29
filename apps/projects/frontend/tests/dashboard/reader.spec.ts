/**
 * The reader (F165.2 to F165.4), a conversation read in the drawer in place of its list: opened from a
 * conversation's item, from a call's, from a row by Call and from a Call's dot in a series, at the call where
 * there is one, each in place of the entry, the conversation's three reads alone asked and one more where the
 * dot does not say which it is. What the engine and the collector say of it stands in its head, on its rail
 * and on its bars, the conversation that started a sub-agent's among it, and the way back leads to the list
 * it was opened from. Its texts gone or refused are told over the calls, which stand, and calls refused in
 * the banner. It is kept current on the walk's event, and a tab come back to and a reload find it where it
 * was read. How its rail, its bars and its place are drawn is the unit tests', beside `reader-calls.tsx`.
 * The figures are the tally's, on two projects of the spec's own.
 */

import type { Page } from '@playwright/test';
import type { components } from '@/lib/api/generated/types';
import { apiPath, isRequestTo } from '../support/api-routes';
import { test, expect } from '../support/fixtures';
import type { Collection } from '../support/collection';
import { NONE_LEFT } from '../support/dashboard-bounds';
import { expectConsoleError, makeUnique } from '../support/helpers';
import { waitForSseEvent } from '../support/helpers/test-events';
import { holdAnswers, PageFetches } from '../support/network';
import { dashboardAddress } from '../support/page-objects/dashboard-page';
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
const readsOf = (conversation: string) => ['calls', 'reading', 'reading/texts'].map((part) => `/api/projects/ui/dashboard/conversations/${conversation}/${part}`);
const paths = (reads: readonly string[]) => [...new Set(reads.map((read) => read.split(' ')[0]))].sort();

/** The view of every conversation of the tally's, the drawer open on them. */
const listing = (chip: string) => `t=all&by=project&m=cost.sum&${chip}&col=none&d=items`;

test.describe('A conversation', () => {
  test('is read whole from its row in the list, its head and its facts, its calls on the rail and each under its bar; the way back finds the list where it was, and nothing but the conversation is asked; from a call’s row it is read at that call, its line and its bar marked', { tag: ['@core', '@wire'] }, async ({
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
    await expect(reader.lines).toHaveCount(7);
    await expect(reader.bars).toHaveCount(7);
    expect(stateOf(page)).toBe(`${state}&it=conversation,${spices.id}`);
    await expect(dashboard.drawerList).toHaveCount(0);

    // What the engine says of a call, under the keys the reader looks it up by: a line's words, a bar's figures, what went wrong and the wait past the cache's lifetime.
    await expect(reader.line('Call 1')).toHaveText(/^\d{2}:\d{2}Read list\.md\$0\.22$/);
    await expect(reader.figures(reader.bar('Call 6'))).toHaveText(['Cost $0.24', 'Took 13s', 'Waited 1h 03m', 'Context 24k', 'Output 300']);
    expect(await reader.wrongs(reader.bar('Call 4'))).toEqual(['Compaction: auto', 'Cache miss: $0.25, compaction']);
    // After midnight the wait may run over it, its line then saying the day too.
    await expect(reader.gaps.last()).toHaveText(/1 h 3 min wait, past the cache’s lifetime$/);

    await reader.back.click();
    await expect(dashboard.drawerNames).toHaveText([SPICES]);
    expect(stateOf(page)).toBe(state);
    await fetches.landed();
    await expect.poll(() => paths(reads())).toEqual(readsOf(spices.id));
    expect(await historyLength(page)).toBe(entries);

    // The one call of it the view holds, by a press and by Enter on its name.
    const calls = state.replace('&ig=conversation', '&ig=call');
    await dashboard.drawerGrain.selectOption({ value: 'call' });
    await expect(dashboard.drawerNames).toHaveText(['Call 4']);
    const call = await dashboard.drawerItem('Call 4').getAttribute('data-key');
    await dashboard.drawerItem('Call 4').click();
    await expect(reader.title).toHaveText(SPICES);
    await expect(reader.bars).toHaveCount(7);
    expect(await reader.selected()).toEqual({ lines: ['Call 4'], bars: ['Call 4'] });
    expect(stateOf(page)).toBe(`${calls}&it=conversation,${spices.id}&call=${call}`);
    await reader.back.click();
    await expect(dashboard.drawerNames).toHaveText(['Call 4']);
    expect(stateOf(page)).toBe(calls);

    await dashboard.drawerItem('Call 4').getByRole('button').focus();
    await page.keyboard.press('Enter');
    await expect(reader.title).toHaveText(SPICES);
    await page.keyboard.press('Escape');
    await expect(dashboard.drawer).toHaveCount(0);
    await expect(dashboard.banner).toHaveCount(0);
  });

  test('is read at a call from its row by Call, asking nothing else, the items of that row behind it; a row of any other By drills', { tag: '@flow' }, async ({ page, people, projects, collection, shell, dashboard }) => {
    const { project, chip, rides } = await tally(people, projects, collection);
    const state = `t=all&by=call&m=cost.sum&${chip}&col=none`;
    const fetches = new PageFetches(page);
    await shell.open(`${projectAddress(project)}${dashboardAddress(state)}`);
    await dashboard.settled();
    await expect(dashboard.rows).toHaveCount(16);
    await fetches.landed();
    const [entries, reads] = [await historyLength(page), dashboard.dashboardReads()];
    // The dearest call, the first of the ride notes'.
    const row = dashboard.rows.first();
    const call = await row.getAttribute('data-key');

    await row.getByTestId('dashboard.row.value').click();

    const { reader } = dashboard;
    await expect(reader.title).toHaveText(RIDES);
    expect(await reader.selected()).toEqual({ lines: ['Call 1'], bars: ['Call 1'] });
    expect(after(page, state)).toMatch(new RegExp(`^&d=items&sel=${call}&it=conversation,[0-9a-f-]+&call=${call}$`));
    await fetches.landed();
    await expect.poll(() => paths(reads())).toEqual(readsOf(rides.id));
    expect(await historyLength(page)).toBe(entries);
    // Behind it stand the items of the row, whose name the press has told the page: the list alone is asked.
    await reader.back.click();
    await expect(dashboard.drawerTitle).toHaveText('Items of Call Call 1');
    await fetches.landed();
    await expect.poll(() => paths(reads())).toEqual([...readsOf(rides.id), '/api/projects/ui/dashboard/items']);

    await dashboard.go(dashboardAddress(state.replace('by=call', 'by=conversation')));
    await expect(dashboard.rows).toHaveCount(4);
    await dashboard.row(JARS).click();
    await expect(dashboard.pathValues).toHaveText([JARS]);
  });

  test('of a sub-agent’s names the one that started it, a press on which reads that one at the call that did; that call’s line of the agent leads back, where the agent that started it sent the first message', { tag: '@flow' }, async ({ page, people, projects, collection, shell, dashboard }) => {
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

    await reader.tools(reader.texts('Call 2')).getByText('Find where the jars are counted', { exact: true }).click();

    await expect(reader.title).toHaveText(JARS);
    expect(stateOf(page)).toMatch(new RegExp(`&it=conversation,${jars.id}$`));
    expect(await historyLength(page)).toBe(entries);
    const task = reader.messages(reader.texts('Call 1'));
    await expect(reader.sender(task)).toHaveText('The agent that started it');
    await expect(reader.words(task)).toHaveText(/^Stir the pot and taste the broth/);
    await reader.back.click();
    await expect(dashboard.drawerNames).toHaveText([SPICES, JARS, CHAT, RIDES]);
  });
});

test('A Call’s dot in a series reads the call’s conversation at it, asked since the dot does not say it, a refusal in the banner with its Retry and a move made meanwhile letting it go; behind it stand the items of its point, in order too, named with nothing looked up', { tag: '@wire' }, async ({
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
  const response = await page.request.get(`${backendUrl}/api/projects/ui/dashboard/series`, { params: { state } });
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
  /** Where the second of the two dots stands, at the top of the one point there is. */
  const dotAt = async () => {
    const surface = (await dashboard.seriesSurface.boundingBox())!;
    const scale = await dashboard.seriesPanel(0).scale.evaluateAll((texts) => texts.map((text) => Number(text.getAttribute('y')) - 4));
    return [surface.x + surface.width * (0.12 + 0.76 * 0.75), (await dashboard.series.boundingBox())!.y + scale.at(-1)!] as const;
  };
  const { width } = (await dashboard.seriesSurface.boundingBox())!;
  const spot = await dotAt();
  await page.mouse.move(...spot);
  await expect(dashboard.tipHeads.last()).toHaveText(/^Call 6 — /);
  expect((await dashboard.tipLines()).at(-1)).toBe('A click reads its conversation, at this call');

  // A move made while the call is asked for lets the opening go.
  const land = await holdAnswers(page, '/api/projects/ui/dashboard/items', '*by%3Dcall*');
  const asked = page.waitForRequest(isRequestTo('/api/projects/ui/dashboard/items'));
  await page.mouse.click(...spot);
  const opening = await asked;
  await expect(dashboard.card).toHaveAttribute('aria-busy', 'true');
  const cancelled = page.waitForEvent('requestfailed', (request) => request === opening);
  await dashboard.items.click();
  expect((await cancelled).failure()?.errorText).toContain('ERR_ABORTED');
  await expect(dashboard.card).toHaveAttribute('aria-busy', 'false');
  await land();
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
  await expect.poll(() => paths(reads())).toEqual([expect.stringMatching(/\/calls$/), expect.stringMatching(/\/reading$/), expect.stringMatching(/\/reading\/texts$/), '/api/projects/ui/dashboard/items']);
  expect(await historyLength(page)).toBe(entries);
  await reader.back.click();
  await expect(dashboard.drawerTitle).toHaveText(/^Items of Quota week (\d+|of \d+ \w+)$/);
  await expect(dashboard.drawerCount).toHaveText('16 calls in 4 conversations');

  // In order, the two calls both one session's, the press on the dot has told the page its point's name.
  await dashboard.go(dashboardAddress(state.replace('by=project&p=time,qweek', 'by=psession&p=order')));
  await expect(dashboard.drawer).toHaveCount(0);
  await expect(dashboard.seriesCaption).toHaveText('Pilot session, in the order created →');
  await dashboard.settled();
  // The room the drawer took is the plot's again.
  await expect.poll(async () => (await dashboard.seriesSurface.boundingBox())!.width).toBeCloseTo(width, 0);
  await page.mouse.move(...(await dotAt()));
  await expect(dashboard.tipHeads.last()).toHaveText(/^Call 6 — /);
  await page.mouse.down();
  await page.mouse.up();
  await expect(reader.title).toHaveText(SPICES);
  const ordered = dashboard.dashboardReads();

  await reader.back.click();

  await expect(dashboard.drawerTitle).toHaveText('Items of Pilot session, in the order created #2 Sort the spices');
  await expect(dashboard.drawerItems).not.toHaveCount(0);
  expect(ordered().filter((read) => read.startsWith(apiPath('/api/projects/ui/dashboard/values')))).toEqual([]);
});

test.describe('The rail', () => {
  test('and the conversation come back where they were read after another tab and a reload, a call selected; the walk’s event reads both again in place', { tag: '@live' }, async ({ page, people, projects, collection, shell, dashboard, deploymentSse }) => {
    // Too low for its calls.
    await setDesktopViewport(page, { width: 1600, height: 300 });
    const { project, chip, spices, handle } = await tally(people, projects, collection);
    await shell.open(`${projectAddress(project)}${dashboardAddress(`${listing(chip)}&it=conversation,${spices.id}`)}`);
    const { reader } = dashboard;
    await expect(reader.bars).toHaveCount(7);
    await expect(reader.title).toHaveText(SPICES);
    await deploymentSse.ensureConnected();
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
  test('says that its transcript is gone, or why the collector refused it, its name, its rail and its bars standing', { tag: '@wire' }, async ({ people, projects, collection, shell, dashboard }) => {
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

  test('stands in the banner with its Retry where its calls are refused, the drawer saying so', { tag: '@wire' }, async ({ page, people, projects, collection, shell, dashboard, dashboardBounds }) => {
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
