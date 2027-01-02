/**
 * The texts of the conversation the reader shows (F165.4), as the collector serves them under the record's
 * calls: what came in since the call before and what the call put out, on the call each belongs to; with
 * them what a call did, on its line of the rail, and its tools' errors, a use that the record says was
 * denied told once. A transcript's text is data: nothing of it is run or fetched. They come in batches, the one that
 * holds the call opened at first, are read again on the walk's event, and say so where they do not come; the
 * place read is found again through each of these. How each text is drawn, how it opens and the place held
 * as more come are the unit tests' beside `reader-texts.tsx`, and how the texts are told is
 * `reader-texts.test.ts`'s. The conversations are the scenarios', on projects of the spec's own: the tally's
 * and the weeks', which declare one kind of work alike, since a kind stays the worker's.
 */

import type { Page, Request } from '@playwright/test';
import type { components } from '@/lib/api/generated/types';
import { COLLECTION } from '@/lib/channel-names';
import { test, expect } from '../support/fixtures';
import type { Collection } from '../support/collection';
import { NONE_LEFT } from '../support/dashboard-bounds';
import { expectConsoleError, makeUnique } from '../support/helpers';
import { waitForSseEvent } from '../support/helpers/test-events';
import { holdAnswers, PageFetches } from '../support/network';
import { dashboardAddress, type DashboardPage } from '../support/page-objects/dashboard-page';
import type { People } from '../support/people';
import type { Projects } from '../support/projects';
import { setDesktopViewport } from '../support/screen';

type Calls = components['schemas']['CallsResponseSchema.ac264a0'];

/** Two projects of the person's, Recipes and Bikes, for a scenario's. */
async function owned(people: People, projects: Projects) {
  const me = await people.signIn();
  const make = (name: string) => projects.make({ name: makeUnique(name), members: [me.handle!] });
  return { handle: me.handle!, recipes: await make('Recipes'), bikes: await make('Bikes') };
}

/** The tally loaded on two projects of the person's: its conversations. */
async function tally(people: People, projects: Projects, collection: Collection) {
  const { handle, recipes, bikes } = await owned(people, projects);
  const [spices, , , rides] = await collection.loadScenario('tally', { 'recipe-box': recipes, 'bike-log': bikes });
  return { handle, project: recipes, spices, rides };
}

/** The view of `project` alone, the drawer open. */
const view = (project: string) => `t=all&by=project&m=cost.sum&c=project:${project}&col=none&d=items`;

/** The address of `project`'s items at `grain`, listed. */
const listed = (project: string, grain: string) => dashboardAddress(`${view(project)}&ig=${grain}`);

/** The address of `conversation` read there, at `more`, the list behind it the project's alone. */
const at = (project: string, conversation: { id: string }, more = '') => dashboardAddress(`${view(project)}&it=conversation,${conversation.id}${more}`);

/** The invented words every text of a scenario's opens with, and some more of them. */
const WORDS = 'Stir the pot and taste the broth';
const OPENS = new RegExp(`^${WORDS}`);

/** The batch of the texts of `conversation` that `request` reads, `first` where it names none; null of any other request. */
function batchOf(request: Request, conversation: { id: string }): string | null {
  const url = new URL(request.url());
  return url.pathname.endsWith(`/${conversation.id}/reading`) ? (url.searchParams.get('batch') ?? 'first') : null;
}

/** What the page reads of the texts of `conversation` from now on, each by its batch. */
function batches(page: Page, conversation: { id: string }): string[] {
  const read: string[] = [];
  page.on('request', (request) => {
    const batch = batchOf(request, conversation);
    if (batch !== null) read.push(batch);
  });
  return read;
}

/** The batches of the texts of `conversation` held on their way until the returned call, but the one that comes first, whose read names none. */
const holdOthers = (page: Page, conversation: { id: string }) => holdAnswers(page, `/api/projects/ui/dashboard/conversations/${conversation.id}/reading`, '*batch=*');

test('A call has what came in with it and what it put out under its bar: a brief says who sent it, a result stands on the call it came in with, a tool call and the harness’s entries are a line each, and the rail says what each call did', { tag: ['@core', '@wire'] }, async ({
  people,
  projects,
  collection,
  shell,
  dashboard,
}) => {
  const { project, spices } = await tally(people, projects, collection);
  await shell.open(at(project, spices));
  const { reader } = dashboard;
  await expect(reader.texts('Call 7')).toBeVisible();
  await expect(reader.conversation).toHaveAttribute('aria-busy', 'false');

  const first = reader.texts('Call 1');
  const brief = reader.messages(first);
  await expect(brief).toHaveCount(1);
  await expect(reader.sender(brief)).toHaveText('Pilot or a script');
  await expect(reader.words(brief)).toHaveText(OPENS);
  await expect(brief.locator('time')).toHaveText(/^\d{2}:\d{2}$/);
  await expect(first.locator('.rd-says')).toHaveText(OPENS);

  // The harness's entries are one line, under which they stand.
  const harness = reader.harness(first);
  await expect(harness.getByRole('button')).toHaveText('Harness: instructions, date');
  await expect(harness).toContainText('/work/RecipeBox/CLAUDE.md');
  await expect(reader.tools(first).getByRole('button')).toHaveText('Readspices/list.md');

  // What it returned came in with the next call.
  const second = reader.texts('Call 2');
  await expect(reader.results(second)).toHaveCount(1);
  await expect(reader.results(second).locator('.rd-head')).toHaveText('Readspices/list.md');
  await expect(reader.results(second)).toContainText(`${WORDS}`);

  // A compaction's summary is the harness's, and what follows the last call stands after it.
  await expect(reader.harness(reader.texts('Call 4')).getByRole('button')).toHaveText('Harness: compact boundary, notice');
  const last = reader.texts('Call 7');
  await expect(last.getByTestId('dashboard.reader.after')).toHaveText('After the last call');
  await expect(reader.results(last).locator('.rd-head')).toHaveText('Editpantry/jars.md');

  await expect(reader.did).toHaveText(['Read list.md', 'Agent Find where the jars are counted', 'Edit list.md', OPENS, OPENS, OPENS, 'Edit jars.md']);
  await expect(dashboard.banner).toHaveCount(0);
});

test('A tool that failed is told on the call that asked for it, by a sign on the rail and in words on the bar, and one whose use was denied by the record’s event alone; what a tool gave stands as written, and a request that failed in Claude Code’s own words', { tag: '@wire' }, async ({ people, projects, collection, shell, dashboard }) => {
  const { recipes, bikes } = await owned(people, projects);
  // An errand of each kind of the weeks' (the root's `libs/python/pilot-scenario/src/pilot_scenario/weeks.py`, `_HAPPENED`), by its place among them.
  const errands = await collection.loadScenario('weeks', { 'recipe-box': recipes, 'bike-log': bikes });
  const [errored, denied, failed, saved] = [errands[6], errands[9], errands[10], errands[36]];
  const { reader } = dashboard;
  await shell.open(at(recipes, failed));
  await expect(reader.texts('Call 6')).toBeAttached();
  expect(await reader.signs(reader.line('Call 5'))).toEqual(['Tool error', 'Burnt']);
  expect(await reader.wrongs(reader.bar('Call 5'))).toEqual(['Tool error: Bash', expect.stringMatching(/^Burnt/)]);
  expect(await reader.signs(reader.line('Call 6'))).toEqual([]);

  const go = async (to: { id: string }, name: string) => {
    await dashboard.go(at(recipes, to).replace(/^[^#]*/, ''));
    await expect(reader.title).toHaveText(name);
    await expect(reader.texts('Call 6')).toBeAttached();
  };
  await go(denied, 'Tune the bike 5');
  await expect(reader.results(reader.texts('Call 6')).locator('.error')).toHaveText('Error');
  const signs = await reader.signs(reader.line('Call 5'));
  expect(signs).toContain('Tool use denied');
  expect(signs).not.toContain('Tool error');

  await go(errored, 'Cook supper 4');
  await expect(reader.texts('Call 6').getByTestId('dashboard.reader.said')).toHaveText(new RegExp(`^Claude Code API Error: ${WORDS}`));

  await go(saved, 'Cook supper 19');
  await expect(reader.results(reader.texts('Call 4'))).toContainText('<persisted-output>');
});

test('A transcript’s text is data: HTML and a script stand as their text, an image as its name, a link that is not the web’s as its words, a terminal’s colours nowhere, and nothing in it is run or fetched', { tag: '@platform' }, async ({ page, people, projects, collection, shell, dashboard }) => {
  const { project, rides } = await tally(people, projects, collection);
  const elsewhere: string[] = [];
  page.on('request', (request) => {
    if (/\.example\b/.test(new URL(request.url()).hostname)) elsewhere.push(request.url());
  });
  await shell.open(at(project, rides));
  const says = dashboard.reader.texts('Call 3').locator('.rd-says');
  await expect(says.locator('p')).toHaveText([
    'Each ride has its day, its distance and its map, as the log has them.',
    'The log wrote <b>new chain</b> beside the last one, with a picture:',
    '[image: The new chain]',
    '<script>document.title = "Ridden"</script>',
    'three rides kept, none dropped',
  ]);
  await expect(says.locator('strong')).toHaveText('distance');
  await expect(says.locator('b, img, script')).toHaveCount(0);
  await expect(says.getByRole('link')).toHaveText(['map']);
  await expect(says.getByRole('link')).toHaveAttribute('href', 'https://maps.example/ride');
  await expect(says.getByRole('link')).toHaveAttribute('target', '_blank');
  // The title of the app's own page, which a script in it would set; the tab's is the shell's.
  expect(await page.evaluate(() => document.title)).not.toBe('Ridden');
  await expect(dashboard.reader.did.last()).toHaveText(/^Each ride has its day, its distance and its map/);
  expect(elsewhere).toEqual([]);
});

test.describe('The batches of a conversation’s texts', () => {
  /** Where the top of `name`'s call stands in the conversation's box. */
  const fromTop = (dashboard: DashboardPage, name: string) => dashboard.reader.fromTop(dashboard.reader.bar(name));

  /** Whether a place that stood at `stood` still does: to the pixel, a line's height being half of one. */
  const stands = (now: number, stood: number) => expect(Math.abs(now - stood)).toBeLessThanOrEqual(1);

  /** The id of the call named `name`. */
  const idOf = (dashboard: DashboardPage, name: string) => dashboard.reader.line(name).getAttribute('data-call');

  test('come with the one that holds the call opened at first, then each of the others once; a step to a call of another batch asks nothing', { tag: '@wire' }, async ({ page, backendUrl, people, projects, collection, shell, dashboard, dashboardBounds }) => {
    await setDesktopViewport(page, { width: 1600, height: 420 });
    const { project, spices } = await tally(people, projects, collection);
    await dashboardBounds.set({ batch: 2 });
    const calls = await page.request.get(`${backendUrl}/api/projects/ui/dashboard/conversations/${spices.id}/calls`, { params: { state: 't=all&by=project&m=cost.sum&col=none' } });
    expect(calls.status(), await calls.text()).toBe(200);
    const fifth = ((await calls.json()) as Calls).calls[4].call;
    const { reader } = dashboard;
    const read = batches(page, spices);
    await shell.open(at(project, spices, `&call=${fifth}`));
    await expect(reader.texts('Call 5')).toBeVisible();
    await expect(reader.conversation).toHaveAttribute('aria-busy', 'false');

    expect(read[0]).toBe('first');
    // The one that came first is read again by its place, where it came before the page heard of the collector's walks.
    expect([...new Set(read)].filter((batch) => batch !== '2').sort()).toEqual(['0', '1', '3', 'first']);
    expect(await reader.selected()).toEqual({ lines: ['Call 5'], bars: ['Call 5'] });

    await dashboard.hears();
    const reads = dashboard.dashboardReads();
    await reader.line('Call 2').click();
    stands(await fromTop(dashboard, 'Call 2'), 0);
    expect(reads()).toEqual([]);
  });

  /** The row of the drawer's list that reads the conversation, or the call, of the key `key`. */
  const item = (dashboard: DashboardPage, page: Page, key: string) => dashboard.drawerItems.and(page.locator(`[data-key="${key}"]`));

  test('still on their way leave a conversation opened anew at another call there, not where it was left in the tab', { tag: '@flow' }, async ({ page, people, projects, collection, shell, dashboard, dashboardBounds }) => {
    await setDesktopViewport(page, { width: 1600, height: 420 });
    const { project, spices } = await tally(people, projects, collection);
    await dashboardBounds.set({ batch: 2 });
    await shell.open(listed(project, 'conversation'));
    const { reader } = dashboard;
    await expect(item(dashboard, page, spices.id)).toBeVisible();
    await dashboard.settled();
    const read = batches(page, spices);
    const land = await holdOthers(page, spices);
    // Left as its first batch has come, further down, the others asked and none of them there.
    await item(dashboard, page, spices.id).click();
    await expect(reader.texts('Call 2')).toBeAttached();
    await expect.poll(() => read).toEqual(expect.arrayContaining(['1', '2', '3']));
    const third = await idOf(dashboard, 'Call 3');
    await reader.conversation.evaluate((box) => (box.scrollTop = 200));
    await expect.poll(() => dashboard.keptScroll('t1')).toMatchObject({ drawer: 200 });
    await expect(reader.texts('Call 3')).toHaveCount(0);
    await reader.back.click();
    await dashboard.drawerGrain.selectOption({ value: 'call' });
    await item(dashboard, page, third!).click();
    await expect(reader.texts('Call 2')).toBeAttached();
    await expect(reader.texts('Call 3')).toHaveCount(0);

    // The rest of them comes, more than once.
    await land();
    await expect(reader.conversation).toHaveAttribute('aria-busy', 'false');
    expect((await reader.selected()).bars).toEqual(['Call 3']);
    stands(await fromTop(dashboard, 'Call 3'), 0);
  });

  test('are read again in place on the walk’s event, the same ones, what was opened standing open, the place read kept; and after a reload the tab come back to finds the place as they come', { tag: '@live' }, async ({
    page,
    people,
    projects,
    collection,
    shell,
    dashboard,
    dashboardBounds,
    hearing,
  }) => {
    await setDesktopViewport(page, { width: 1600, height: 420 });
    const { handle, project, spices } = await tally(people, projects, collection);
    await dashboardBounds.set({ batch: 2 });
    await shell.open(at(project, spices));
    await hearing.settled(COLLECTION);
    const { reader } = dashboard;
    await expect(reader.conversation).toHaveAttribute('aria-busy', 'false');
    await reader.line('Call 5').click();
    const before = await fromTop(dashboard, 'Call 6');
    // Scrolled, and in the same frame something opened above the place.
    const tool = reader.tools(reader.texts('Call 2'));
    await tool.getByRole('button', { expanded: false }).evaluate((button: HTMLElement) => {
      button.closest('.rd-conversation')!.scrollTop += 60;
      button.click();
    });
    await expect(tool.getByRole('button', { expanded: true })).toHaveCount(1);
    await expect(tool.getByText('description:')).toBeAttached();
    const stood = before - 60;
    await expect.poll(async () => Math.abs((await fromTop(dashboard, 'Call 6')) - stood)).toBeLessThanOrEqual(1);

    const [another, one] = [await projects.make({ name: makeUnique('Pantry'), members: [handle] }), await projects.make({ name: makeUnique('Rides'), members: [handle] })];
    await collection.loadScenario('tally', { 'recipe-box': another, 'bike-log': one });
    const fetches = new PageFetches(page);
    const read = batches(page, spices);
    expect((await collection.walk()).announced).toBe(true);
    await waitForSseEvent(page, { streamId: 'collection_changed', phase: 'message', event: 'collection_changed' });
    await expect.poll(() => read.length).toBe(4);
    await fetches.landed();
    expect([...read].sort()).toEqual(['0', '1', '2', '3']);
    await expect(tool.getByRole('button', { expanded: true })).toHaveCount(1);
    stands(await fromTop(dashboard, 'Call 6'), stood);

    await expect(reader.conversation).toHaveAttribute('aria-busy', 'false');
    // What was opened is gone after a reload, and with it its height above the place.
    await tool.getByRole('button', { expanded: true }).dispatchEvent('click');
    // A place in the first batch, though the call selected is in the third, which comes first and is long enough to reach it.
    await reader.conversation.evaluate((box) => (box.scrollTop = 320));
    await expect.poll(() => dashboard.keptScroll('t1')).toMatchObject({ drawer: 320 });
    const place = await fromTop(dashboard, 'Call 2');
    await dashboard.newView.click();
    await page.reload();
    await expect(dashboard.lineTabs).toHaveCount(2);
    const again = batches(page, spices);
    const land = await holdOthers(page, spices);
    await dashboard.lineTabs.first().click();
    await expect(reader.texts('Call 6')).toBeAttached();
    await expect.poll(() => again).toEqual(expect.arrayContaining(['0', '1', '3']));
    await expect(reader.texts('Call 2')).toHaveCount(0);
    await land();
    await expect(reader.conversation).toHaveAttribute('aria-busy', 'false');
    expect(await reader.scrollTop()).toBe(320);
    stands(await fromTop(dashboard, 'Call 2'), place);
  });

  test('that do not come say so under their calls, those that came standing, in the banner with its Retry; the rail says there what the labeller does', { tag: '@wire' }, async ({ page, people, projects, collection, shell, dashboard, dashboardBounds }) => {
    const { project, spices } = await tally(people, projects, collection);
    await dashboardBounds.set({ batch: 4 });
    await shell.open(listed(project, 'conversation'));
    const { reader } = dashboard;
    const conversation = item(dashboard, page, spices.id);
    await expect(conversation).toBeVisible();
    await dashboard.settled();
    const read = batches(page, spices);
    const land = await holdOthers(page, spices);
    await conversation.click();
    // Away with the second batch on its way, whose read ends there, so that the page holds the first alone.
    await expect(reader.texts('Call 4')).toBeAttached();
    await expect.poll(() => read).toContain('1');
    await expect(reader.texts('Call 5')).toHaveCount(0);
    const left = page.waitForEvent('requestfailed', (request) => batchOf(request, spices) === '1');
    await reader.back.click();
    expect((await left).failure()?.errorText).toContain('ERR_ABORTED');
    await land();

    await expectConsoleError(page, /409/);
    await dashboardBounds.set({ batch: 4, timeout_seconds: NONE_LEFT });
    await conversation.click();
    await expect(dashboard.bannerText).toContainText('time');
    await expect(reader.absent).toHaveText(['The texts did not load', 'The texts did not load', 'The texts did not load']);
    await expect(reader.texts('Call 4')).toBeAttached();
    await expect(reader.did).toHaveText(['Read list.md', 'Agent Find where the jars are counted', 'Edit list.md', OPENS, 'Muse', 'Muse', 'Stir']);

    await dashboardBounds.set({ batch: 4 });
    await dashboard.retry.click();
    await expect(reader.texts('Call 7')).toBeAttached();
    await expect(reader.absent).toHaveCount(0);
    await expect(dashboard.banner).toHaveCount(0);
  });
});
