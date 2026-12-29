/**
 * The long texts of the conversation the reader shows (F165.5), as they come from the server: the full ones
 * follow in one answer, or each as it opens where there is more than that, which a line under the head says
 * (F154.7, F165.7), and one that does not come says so. What the person opened stands open in the page, as
 * they come back from the list or from another tab, and is folded after a reload, which finds the same
 * place. How each kind folds and opens, what the browser's search finds in it and the place held as a text
 * grows are the unit tests' beside `reader-fold.tsx`; where each kind folds and how the whole is put in place
 * are `reader-folds.test.ts`'s and `reader-whole.test.ts`'s. The conversations are the tally's, on projects of
 * the spec's own: its job reads a log of 1,490 lines.
 */

import type { Locator, Page } from '@playwright/test';
import { apiParts } from '../support/api-routes';
import { test, expect } from '../support/fixtures';
import type { Collection } from '../support/collection';
import { NONE_LEFT } from '../support/dashboard-bounds';
import { expectConsoleError, makeUnique } from '../support/helpers';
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
  const [, , chat, rides] = await collection.loadScenario('tally', { 'recipe-box': recipes, 'bike-log': bikes });
  const at = ({ id }: { id: string }) => `${projectAddress(bikes)}${dashboardAddress(`t=all&by=project&m=cost.sum&c=project:${bikes}&col=none&d=items&it=conversation,${id}`)}`;
  return { chat, rides, at };
}

/** What the page asks of a conversation's texts whole from now on: all of them, `texts`, or a block, by its place. */
function wholes(page: Page): string[] {
  const read: string[] = [];
  const [texts, block] = ['texts', 'block'].map((part) => apiParts(`/api/projects/ui/dashboard/conversations/*/reading/${part}`));
  page.on('request', (request) => {
    const url = new URL(request.url());
    if (texts(url.pathname) !== null) read.push('texts');
    if (block(url.pathname) !== null) read.push(`${url.searchParams.get('part')} ${url.searchParams.get('index')}`);
  });
  return read;
}

/** Every text there is to come has come. */
const drawn = (reader: DashboardReader) => expect(reader.conversation).toHaveAttribute('aria-busy', 'false');

/** The log the job read, under its second call. */
const log = (reader: DashboardReader): Locator => reader.results(reader.texts('Call 2'));

const FIRST_HIDDEN = 'Ride 7: 15 km along the canal';
const CHAIN = 'the new chain went on after it';

test('What was opened stands open as the person comes back to the conversation from its list and to its tab, where it was read, and is folded after a reload, which finds the same place', { tag: '@persist' }, async ({ page, people, projects, collection, shell, dashboard }) => {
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

test('The full texts follow in one answer: the agent’s words are whole, and a long result opens to its last line', { tag: ['@core', '@wire'] }, async ({ page, people, projects, collection, shell, dashboard }) => {
  await setDesktopViewport(page, { width: 1600, height: 420 });
  const { chat, rides, at } = await tally(people, projects, collection);
  const asked = wholes(page);
  await shell.open(at(chat));
  const { reader } = dashboard;
  await drawn(reader);
  const says = reader.texts('Call 2').locator('.rd-says');
  await expect(says).toContainText('The fennel on the last shelf is all that needs no buying.');
  // Ada's message is hers, as the record has who she is.
  await expect(reader.texts('Call 1').getByTestId('dashboard.reader.message.person')).toHaveText('Ada Example');
  await expect(reader.cut).toHaveCount(0);
  expect(asked).toEqual(['texts']);

  // The log's title in the first frame that has it with nothing more on its way: until then the conversation is said to be filled still, by which a tab come back to finds its place.
  const title = page.waitForFunction(() => {
    const heads = document.querySelectorAll('.rd-conversation[aria-busy="false"] .rd-head');
    return Array.from(heads, (head) => head.textContent!).find((words) => words.startsWith('Readprojects/bike-log/rides.md'));
  });
  await dashboard.go(at(rides).replace(/^[^#]*/, ''));
  expect(await (await title).jsonValue()).toBe('Readprojects/bike-log/rides.md1,490 lines');
  await expect(reader.facts).toHaveText(/\$1\.18/);
  await reader.foldTitle(log(reader)).click();
  await expect(log(reader).getByText(CHAIN)).toBeVisible();
  await expect(reader.rest).toHaveCount(0);
  await expect(reader.thinking(reader.texts('Call 3'))).toContainText('Then the map is all that is left');
  expect(asked).toEqual(['texts', 'texts']);
});

test.describe('A conversation of more text than comes at once', () => {
  test('says so under its head, and each long block asks for its rest as it opens, the agent’s words among them; a tab come back to has it whole', { tag: '@wire' }, async ({ page, people, projects, collection, shell, dashboard }) => {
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
    await dashboard.newView.click();
    await dashboard.lineTabs.first().click();
    await expect(result.getByText(CHAIN)).toBeVisible();
    await drawn(reader);

    // The agent's words end where they were cut, and open there.
    await dashboard.go(at(chat).replace(/^[^#]*/, ''));
    await expect(reader.title).toHaveText('Project chat');
    await drawn(reader);
    const answer = reader.texts('Call 2').locator('.rd-says');
    await expect(answer).not.toContainText('The fennel on the last shelf');
    const all = answer.getByRole('button', { name: 'Show all' });
    asked.length = 0;
    await all.click();
    await expect(answer).toContainText('The fennel on the last shelf is all that needs no buying.');
    expect(asked).toEqual(['sent 0']);
  });

  test('says that a block’s rest did not load, in the banner with its Retry, what it had standing', { tag: '@wire' }, async ({ page, people, projects, collection, shell, dashboard, dashboardBounds }) => {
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
