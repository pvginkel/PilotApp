/**
 * The long texts of the conversation the reader shows (F165.5): a tool's result, thinking, an entry of the
 * harness's and a message show their first lines and fade out at their foot, opened in place from the title,
 * from the fade or from a message's own control, with no scrollbar; the browser's search opens a folded one
 * that holds a hit. What the person opened is the page's, gone after a reload. The full texts follow in one
 * answer, or come as they open where there is more than that, which a line under the head says (F154.7,
 * F165.7), and nothing that comes moves the place read. Where each kind folds and how the whole is put in
 * place is `reader-folds-rules.spec.ts`'s. The conversations are the tally's, on projects of the spec's own:
 * its job reads a log of 1,490 lines.
 */

import type { Locator, Page } from '@playwright/test';
import { test, expect } from '../support/fixtures';
import type { Collection } from '../support/collection';
import { NONE_LEFT } from '../support/dashboard-bounds';
import { dragLine } from '../support/drag-line';
import { expectConsoleError, makeUnique } from '../support/helpers';
import { slowNetwork } from '../support/network';
import { dashboardAddress } from '../support/page-objects/dashboard-page';
import type { DashboardReader } from '../support/page-objects/dashboard-reader';
import type { People } from '../support/people';
import { projectAddress, type Projects } from '../support/projects';
import { setDesktopViewport } from '../support/screen';

/** The tally loaded on two projects of the person's: its conversations, and the address of one read there. */
async function tally(people: People, projects: Projects, collection: Collection) {
  const me = await people.signIn();
  const make = (name: string) => projects.make({ name: makeUnique(name), members: [me.handle!] });
  const [recipes, bikes] = [await make('Recipes'), await make('Bikes')];
  const [spices, , chat, rides] = await collection.loadScenario('tally', { 'recipe-box': recipes, 'bike-log': bikes });
  const at = ({ id }: { id: string }) => `${projectAddress(bikes)}${dashboardAddress(`t=all&by=project&m=cost.sum&c=project:${bikes}&col=none&d=items&it=conversation,${id}`)}`;
  return { spices, chat, rides, at };
}

/** What the page asks of a conversation's texts whole from now on: all of them, `texts`, or a block, by its place. */
function wholes(page: Page): string[] {
  const read: string[] = [];
  page.on('request', (request) => {
    const url = new URL(request.url());
    if (url.pathname.endsWith('/reading/texts')) read.push('texts');
    if (url.pathname.endsWith('/reading/block')) read.push(`${url.searchParams.get('part')} ${url.searchParams.get('index')}`);
  });
  return read;
}

/** Every text there is to come has come. */
const drawn = (reader: DashboardReader) => expect(reader.conversation).toHaveAttribute('aria-busy', 'false');

/** The log the job read, under its second call. */
const log = (reader: DashboardReader): Locator => reader.results(reader.texts('Call 2'));

const LAST_SHOWN = 'Ride 6: 14 km along the canal';
const FIRST_HIDDEN = 'Ride 7: 15 km along the canal';
const CHAIN = 'the new chain went on after it';

/** Whether a place that stood at `stood` still does: to the pixel, a line's height being half of one. */
const stands = (now: number, stood: number) => expect(Math.abs(now - stood)).toBeLessThanOrEqual(1);

test('A long result, thinking and an entry of the harness’s show their first lines and fade out at their foot, opened in place from the title and from the fade, with no scrollbar, and folded again from the title; a short one shows whole and opens nothing', { tag: '@core' }, async ({
  page,
  people,
  projects,
  collection,
  shell,
  dashboard,
}) => {
  await setDesktopViewport(page, { width: 1600, height: 900 });
  const { rides, at } = await tally(people, projects, collection);
  await shell.open(at(rides));
  const { reader } = dashboard;
  await drawn(reader);

  const result = log(reader);
  const title = reader.foldTitle(result);
  await expect(title).toHaveText('Readprojects/bike-log/rides.md1,490 lines');
  await expect(title).toHaveAttribute('aria-expanded', 'false');
  expect(await reader.foldBox(result)).toEqual({ height: 108, scrolls: false });
  expect(await reader.wordsAt(LAST_SHOWN)).toMatchObject({ inSight: true });
  await expect(result.getByText(CHAIN)).toBeHidden();

  // Its fade is where its last lines are, under the pointer there, and opens it where it stands.
  const stood = (await reader.wordsAt(LAST_SHOWN))!.top;
  await reader.fade(result).click();
  await expect(title).toHaveAttribute('aria-expanded', 'true');
  await expect(reader.fade(result)).toHaveCount(0);
  await expect(result.getByText(CHAIN)).toBeVisible();
  stands((await reader.wordsAt(LAST_SHOWN))!.top, stood);
  expect(await reader.wordsAt(FIRST_HIDDEN)).toMatchObject({ inSight: true });
  const open = await reader.foldBox(result);
  expect(open.height).toBeGreaterThan(1_490 * 18 - 1);
  expect(open.scrolls).toBe(false);
  await title.click();
  await expect(result.getByText(CHAIN)).toBeHidden();
  expect((await reader.foldBox(result)).height).toBe(108);
  await title.click();
  await expect(result.getByText(CHAIN)).toBeVisible();
  await title.click();

  // Its thinking shows three lines, and what an edit answered is short.
  const last = reader.texts('Call 3');
  const thinking = reader.thinking(last);
  expect((await reader.foldBox(thinking)).height).toBe(63);
  await expect(thinking.getByText('Then the map is all that is left')).toBeHidden();
  await reader.foldTitle(thinking).click();
  await expect(thinking.getByText('Then the map is all that is left')).toBeVisible();
  await expect(reader.results(last).locator('.rd-head')).toHaveText('Editprojects/bike-log/rides.md');
  await expect(reader.foldTitle(reader.results(last))).toHaveCount(0);
  await expect(reader.fade(reader.results(last))).toHaveCount(0);

  // An entry folds by the lines its one long line wraps to.
  const harness = reader.harness(reader.texts('Call 1'));
  await harness.getByRole('button').first().click();
  const entry = harness.getByTestId('dashboard.reader.harness.entry');
  await expect(reader.foldTitle(entry)).toHaveText('Instructions');
  expect((await reader.foldBox(entry)).height).toBe(54);
  await reader.fade(entry).click();
  await expect(reader.foldTitle(entry)).toHaveAttribute('aria-expanded', 'true');
  expect((await reader.foldBox(entry)).height).toBeGreaterThan(500);
});

test('A message folds where it wraps past its first lines in the drawer’s width, and shows whole in a wider one; its control opens it and folds it, its head back in sight', async ({ page, people, projects, collection, shell, dashboard }) => {
  await setDesktopViewport(page, { width: 1600, height: 420 });
  const { spices, at } = await tally(people, projects, collection);
  await shell.open(at(spices));
  const { reader } = dashboard;
  await drawn(reader);
  const message = reader.messages(reader.texts('Call 1'));
  await expect(reader.toggle(message)).toHaveCount(0);

  // Dragged as narrow as it goes, 380 characters take more than eight lines.
  await dragLine(page, dashboard.drawerDivider, 700);
  await expect(reader.toggle(message)).toHaveAccessibleName('Show all');
  await expect(reader.fade(message)).toHaveCount(1);
  expect(await reader.foldBox(message)).toEqual({ height: 192, scrolls: false });
  await reader.toggle(message).click();
  await expect(reader.toggle(message)).toHaveAccessibleName('Fold');
  const { height } = await reader.foldBox(message);
  expect(height).toBeGreaterThan(192);

  // Its control at its foot, its head out of sight above.
  await reader.conversation.evaluate((box, by) => (box.scrollTop = by), height);
  expect(await reader.fromTop(message)).toBeLessThan(-100);
  await reader.toggle(message).click();
  await expect.poll(() => reader.fromTop(message)).toBeGreaterThan(0);
  expect(await reader.fromTop(message)).toBeLessThan(60);
  expect((await reader.foldBox(message)).height).toBe(192);

  await dragLine(page, dashboard.drawerDivider, -700);
  await expect(reader.toggle(message)).toHaveCount(0);
  await expect(reader.fade(message)).toHaveCount(0);
});

test('The browser’s search finds what is folded and opens it, the hit in sight: past a result’s first lines, and in an entry’s first line, cut off where it wraps, under the harness’s closed line', async ({ page, people, projects, collection, shell, dashboard }) => {
  await setDesktopViewport(page, { width: 1600, height: 420 });
  const { spices, rides, at } = await tally(people, projects, collection);
  await shell.open(at(rides));
  const { reader } = dashboard;
  await drawn(reader);
  await expect(reader.foldTitle(log(reader))).toHaveAttribute('aria-expanded', 'false');
  // Read further down, what is found is above the place read.
  await reader.conversation.evaluate((box) => (box.scrollTop = box.scrollHeight));
  await expect.poll(() => reader.fromTop(reader.fade(log(reader)))).toBeLessThan(-32);

  await reader.search(CHAIN);

  await expect(reader.foldTitle(log(reader))).toHaveAttribute('aria-expanded', 'true');
  await expect.poll(() => reader.wordsAt(CHAIN)).toMatchObject({ inSight: true });

  // The search's own box opens a text and goes to the hit in one step, where a link's takes two.
  await reader.conversation.evaluate((box) => (box.scrollTop = 0));
  await reader.foldTitle(log(reader)).click();
  await expect(reader.foldTitle(log(reader))).toHaveAttribute('aria-expanded', 'false');
  await reader.conversation.evaluate((box) => (box.scrollTop = box.scrollHeight));
  await expect.poll(() => reader.fromTop(reader.fade(log(reader)))).toBeLessThan(-32);
  await log(reader).evaluate((block, words) => {
    const past = block.querySelector('[hidden="until-found"]')!;
    past.dispatchEvent(new Event('beforematch', { bubbles: true }));
    const box = block.closest('.rd-conversation')!;
    const hit = document.createRange();
    hit.setStart(past.firstChild!, past.textContent!.indexOf(words));
    box.scrollTop += hit.getBoundingClientRect().top - box.getBoundingClientRect().top - box.clientHeight / 2;
  }, CHAIN);
  await expect.poll(() => reader.wordsAt(CHAIN)).toMatchObject({ inSight: true });
  await page.evaluate(() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))));
  expect(await reader.wordsAt(CHAIN)).toMatchObject({ inSight: true });

  await dashboard.go(at(spices).replace(/^[^#]*/, ''));
  await expect(reader.title).toHaveText('Sort the spices');
  await drawn(reader);
  const harness = reader.harness(reader.texts('Call 1'));
  await expect(harness.getByRole('button').first()).toHaveAttribute('aria-expanded', 'false');
  await reader.search('/work/RecipeBox/CLAUDE.md');
  await expect(harness.locator('.rd-row')).toHaveAttribute('aria-expanded', 'true');
  await expect(reader.foldTitle(harness)).toHaveAttribute('aria-expanded', 'true');
  await expect.poll(() => reader.wordsAt('/work/RecipeBox/CLAUDE.md')).toMatchObject({ inSight: true });
});

test('A text opens under what the person reads of it, its title out of sight as well', async ({ page, people, projects, collection, shell, dashboard }) => {
  await setDesktopViewport(page, { width: 1600, height: 420 });
  const { rides, at } = await tally(people, projects, collection);
  await shell.open(at(rides));
  const { reader } = dashboard;
  await drawn(reader);
  const result = log(reader);
  await result.evaluate((block) => {
    const box = block.closest('.rd-conversation')!;
    box.scrollTop += block.getBoundingClientRect().top - box.getBoundingClientRect().top + 50;
  });
  await expect.poll(() => reader.fromTop(result)).toBeLessThan(-40);
  const stood = (await reader.wordsAt(LAST_SHOWN))!.top;

  await reader.fade(result).click();

  await expect(result.getByText(CHAIN)).toBeVisible();
  await expect.poll(async () => (await reader.wordsAt(FIRST_HIDDEN))!.inSight).toBe(true);
  stands((await reader.wordsAt(LAST_SHOWN))!.top, stood);
});

test('What was opened stands open as the person comes back to the conversation from its list and to its tab, where it was read, and is folded after a reload, which finds the same place', async ({ page, people, projects, collection, shell, dashboard }) => {
  await setDesktopViewport(page, { width: 1600, height: 420 });
  const { rides, at } = await tally(people, projects, collection);
  await shell.open(at(rides));
  const { reader } = dashboard;
  await drawn(reader);
  await reader.foldTitle(log(reader)).click();
  const tool = reader.tools(reader.texts('Call 2'));
  await tool.getByRole('button').click();
  const last = reader.results(reader.texts('Call 3'));
  await reader.conversation.evaluate((box) => (box.scrollTop = box.scrollHeight - box.clientHeight - 200));
  const stood = await reader.fromTop(last);
  const asOpened = async () => {
    await drawn(reader);
    await expect(reader.foldTitle(log(reader))).toHaveAttribute('aria-expanded', 'true');
    await expect(tool.getByRole('button')).toHaveAttribute('aria-expanded', 'true');
    await expect.poll(async () => Math.abs((await reader.fromTop(last)) - stood)).toBeLessThanOrEqual(1);
  };

  await reader.back.click();
  await expect(dashboard.drawerList).toBeVisible();
  await dashboard.drawerItem('Tidy the ride notes').click();
  await asOpened();

  await dashboard.newView.click();
  await expect(dashboard.lineTabs).toHaveCount(2);
  await dashboard.lineTabs.first().click();
  await asOpened();

  await page.reload();
  await drawn(reader);
  await expect(reader.foldTitle(log(reader))).toHaveAttribute('aria-expanded', 'false');
  await expect(tool.getByRole('button')).toHaveAttribute('aria-expanded', 'false');
  await expect.poll(async () => Math.abs((await reader.fromTop(last)) - stood)).toBeLessThanOrEqual(1);
});

test('The full texts follow in one answer, a text open meanwhile growing where it stands and the place read under it held; the agent’s words are whole with nothing to open', async ({ page, people, projects, collection, shell, dashboard }) => {
  await setDesktopViewport(page, { width: 1600, height: 420 });
  const { chat, rides, at } = await tally(people, projects, collection);
  const asked = wholes(page);
  await shell.open(at(chat));
  const { reader } = dashboard;
  await drawn(reader);
  const says = reader.texts('Call 2').locator('.rd-says');
  await expect(says).toContainText('The fennel on the last shelf is all that needs no buying.');
  await expect(reader.fade(reader.texts('Call 2'))).toHaveCount(1);
  await expect(reader.cut).toHaveCount(0);
  expect(asked).toEqual(['texts']);

  const restore = await slowNetwork(page, 2_000);
  await dashboard.go(at(rides).replace(/^[^#]*/, ''));
  await expect(reader.facts).toHaveText(/\$1\.18/);
  await reader.foldTitle(log(reader)).click();
  await expect(reader.rest).toHaveText('Loading the rest…');
  await expect(reader.foldTitle(log(reader))).toHaveText(/48,000 characters$/);
  await expect(log(reader)).toContainText(/ …/);
  await reader.conversation.evaluate((box) => (box.scrollTop = box.scrollHeight - box.clientHeight - 150));
  const last = reader.results(reader.texts('Call 3'));
  const stood = await reader.fromTop(last);
  await expect(reader.conversation).toHaveAttribute('aria-busy', 'true');

  await expect(reader.foldTitle(log(reader))).toHaveText(/1,490 lines$/);
  await restore();
  await expect(reader.rest).toHaveCount(0);
  await expect(log(reader).getByText(CHAIN)).toBeVisible();
  await expect.poll(async () => Math.abs((await reader.fromTop(last)) - stood)).toBeLessThanOrEqual(1);
  expect(asked).toEqual(['texts', 'texts']);
});

test.describe('A conversation of more text than comes at once', () => {
  test('says so under its head, and each long block asks for its rest as it opens, the agent’s words among them, the place read held; a tab come back to has it whole', async ({ page, people, projects, collection, shell, dashboard }) => {
    await setDesktopViewport(page, { width: 1600, height: 420 });
    const { chat, rides, at } = await tally(people, projects, collection);
    await collection.goesOn(rides, 2_000_001);
    await collection.goesOn(chat, 2_000_001);
    const asked = wholes(page);
    await shell.open(at(rides));
    const { reader } = dashboard;
    await drawn(reader);
    await expect(reader.cut).toHaveText('It holds 2.1 million characters: a long block loads the rest of its text as it opens');
    const result = log(reader);
    await expect(reader.foldTitle(result)).toHaveText(/48,000 characters$/);
    await expect(result).not.toContainText(CHAIN);
    expect(asked).toEqual([]);

    await reader.foldTitle(result).click();
    await expect(result.getByText(CHAIN)).toBeVisible();
    await expect(reader.foldTitle(result)).toHaveText(/1,490 lines$/);
    await expect(reader.rest).toHaveCount(0);
    expect(asked).toEqual(['sent 1']);
    // The person's long line that made it so is cut still, and folded.
    await expect(reader.fade(reader.messages(reader.texts('Call 3')))).toHaveCount(1);
    await dashboard.newView.click();
    await dashboard.lineTabs.first().click();
    await expect(result.getByText(CHAIN)).toBeVisible();
    await drawn(reader);

    // The agent's words fade out where they were cut, and open there.
    await dashboard.go(at(chat).replace(/^[^#]*/, ''));
    await expect(reader.title).toHaveText('Project chat');
    await drawn(reader);
    const answer = reader.texts('Call 2').locator('.rd-says');
    await expect(answer).not.toContainText('The fennel on the last shelf');
    const all = answer.getByRole('button', { name: 'Show all' });
    asked.length = 0;
    await all.focus();
    await expect.poll(async () => (await reader.wordsAt('Shelf 22'))!.inSight).toBe(true);
    const stood = (await reader.wordsAt('Shelf 22'))!.top;
    await page.keyboard.press('Enter');
    await expect(answer).toContainText('The fennel on the last shelf is all that needs no buying.');
    await expect(all).toHaveCount(0);
    expect(asked).toEqual(['sent 0']);
    stands((await reader.wordsAt('Shelf 22'))!.top, stood);
  });

  test('says that a block’s rest did not load, in the banner with its Retry, what it had standing', async ({ page, people, projects, collection, shell, dashboard, dashboardBounds }) => {
    const { rides, at } = await tally(people, projects, collection);
    await collection.goesOn(rides, 2_000_001);
    await shell.open(at(rides));
    const { reader } = dashboard;
    await drawn(reader);
    await expectConsoleError(page, /409/);
    await dashboardBounds.set({ timeout_seconds: NONE_LEFT });
    await reader.foldTitle(log(reader)).click();
    await expect(reader.rest).toHaveText('The rest did not load');
    await expect(dashboard.bannerText).toContainText('time');
    await expect(log(reader).getByText(FIRST_HIDDEN)).toBeVisible();

    await dashboardBounds.set({});
    await dashboard.retry.click();
    await expect(log(reader).getByText(CHAIN)).toBeVisible();
    await expect(reader.rest).toHaveCount(0);
    await expect(dashboard.banner).toHaveCount(0);
  });
});
