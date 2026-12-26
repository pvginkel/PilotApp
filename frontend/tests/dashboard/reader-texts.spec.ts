/**
 * The texts of the conversation the reader shows (F165.4), under each call's bar: what came in since the call
 * before and what the call put out. A message stands in the chat's bubble, who sent it over it where no
 * person did, one a person sent in one of Pilot's chats their own words alone; a tool's result under what its
 * call was given; a tool call and what Claude Code added a line each, which opens; a call that started a
 * sub-agent reads that one's conversation. With the texts come what a call did, on its line of the rail, and
 * its tools' errors. A transcript's text is data: nothing of it is run or fetched. The batch that holds the
 * call opened at comes first and the others leave the place read where it is. How the texts are told is
 * `reader-texts-rules.spec.ts`'s. The conversations are the scenarios', on projects of the spec's own: the
 * tally's and the weeks', which declare one kind of work alike, since a kind stays the worker's.
 */

import type { Page } from '@playwright/test';
import { test, expect } from '../support/fixtures';
import type { Collection } from '../support/collection';
import { NONE_LEFT } from '../support/dashboard-bounds';
import { expectConsoleError, makeUnique } from '../support/helpers';
import { waitForSseEvent } from '../support/helpers/test-events';
import { PageFetches, slowNetwork } from '../support/network';
import { dashboardAddress, type DashboardPage } from '../support/page-objects/dashboard-page';
import type { People } from '../support/people';
import { projectAddress, type Projects } from '../support/projects';
import { setDesktopViewport } from '../support/screen';

/** Two projects of the person's, Recipes and Bikes, for a scenario's. */
async function owned(people: People, projects: Projects) {
  const me = await people.signIn();
  const make = (name: string) => projects.make({ name: makeUnique(name), members: [me.handle!] });
  return { handle: me.handle!, recipes: await make('Recipes'), bikes: await make('Bikes') };
}

/** The tally loaded on two projects of the person's: its conversations. */
async function tally(people: People, projects: Projects, collection: Collection) {
  const { handle, recipes, bikes } = await owned(people, projects);
  const [spices, jars, chat, rides] = await collection.loadScenario('tally', { 'recipe-box': recipes, 'bike-log': bikes });
  return { handle, project: recipes, spices, jars, chat, rides };
}

/** The view of `project` alone, the drawer open. */
const view = (project: string) => `t=all&by=project&m=cost.sum&c=project:${project}&col=none&d=items`;

/** The address of `project`'s items at `grain`, listed. */
const listed = (project: string, grain: string) => `${projectAddress(project)}${dashboardAddress(`${view(project)}&ig=${grain}`)}`;

/** The address of `conversation` read there, at `more`, the list behind it the project's alone. */
const at = (project: string, conversation: { id: string }, more = '') => `${projectAddress(project)}${dashboardAddress(`${view(project)}&it=conversation,${conversation.id}${more}`)}`;

/** The invented words every text of a scenario's opens with, and some more of them. */
const WORDS = 'Stir the pot and taste the broth';
const OPENS = new RegExp(`^${WORDS}`);

/** What the page reads of the texts of `conversation` from now on, each by its batch, `first` where it names none. */
function batches(page: Page, conversation: { id: string }): string[] {
  const read: string[] = [];
  page.on('request', (request) => {
    const url = new URL(request.url());
    if (url.pathname.endsWith(`/${conversation.id}/reading`)) read.push(url.searchParams.get('batch') ?? 'first');
  });
  return read;
}

test('A call has what came in with it and what it put out under its bar: a brief says who sent it, a result stands on the call it came in with, a tool call and the harness’s lines open to the whole of them, and the rail says what each call did', { tag: '@core' }, async ({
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
  await expect(reader.results(first)).toHaveCount(0);
  await expect(first.locator('.rd-says')).toHaveText(OPENS);

  // The harness's lines are one, which opens to them.
  const harness = reader.harness(first);
  await expect(harness).toHaveCount(1);
  await expect(harness.getByRole('button')).toHaveText('Harness: instructions, date');
  await expect(harness.getByTestId('dashboard.reader.harness.entry').first()).toBeHidden();
  await harness.getByRole('button').click();
  await expect(harness.getByTestId('dashboard.reader.harness.entry').locator('.name')).toHaveText(['Instructions', 'Date']);
  await expect(harness.getByTestId('dashboard.reader.harness.entry').last()).toBeVisible();

  // A tool call opens to all it was given; closed, the browser's search still finds it, and opens it.
  const read = reader.tools(first);
  await expect(read.getByRole('button')).toHaveText('Readspices/list.md');
  await expect(read.locator('[hidden="until-found"]')).toHaveText('file_path: spices/list.md');
  await expect(read.getByText('file_path')).toBeHidden();
  await read.getByRole('button').click();
  await expect(read.getByRole('button')).toHaveAttribute('aria-expanded', 'true');
  await expect(read.getByText('file_path: spices/list.md')).toBeVisible();
  await read.getByRole('button').click();
  await expect(read.getByText('file_path')).toBeHidden();
  await read.locator('[hidden="until-found"]').dispatchEvent('beforematch');
  await expect(read.getByText('file_path')).toBeVisible();

  // What it returned came in with the next call, whole.
  const second = reader.texts('Call 2');
  await expect(reader.results(second)).toHaveCount(1);
  await expect(reader.results(second).locator('.rd-head')).toHaveText('Readspices/list.md');
  await expect(reader.results(second)).toContainText(`${WORDS}`);
  await expect(reader.results(second)).not.toContainText('…');
  await expect(reader.messages(second)).toHaveCount(0);

  // A compaction's summary is the harness's, and what follows the last call stands after it.
  await expect(reader.harness(reader.texts('Call 4')).getByRole('button')).toHaveText('Harness: compact boundary, notice');
  const last = reader.texts('Call 7');
  await expect(last.getByTestId('dashboard.reader.after')).toHaveText('After the last call');
  await expect(reader.results(last).locator('.rd-head')).toHaveText('Editpantry/jars.md');
  await expect(first.getByTestId('dashboard.reader.after')).toHaveCount(0);

  await expect(reader.did).toHaveText(['Read list.md', 'Agent Find where the jars are counted', 'Edit list.md', OPENS, OPENS, OPENS, 'Edit jars.md']);
  await expect(dashboard.banner).toHaveCount(0);
});

test('A call that started a sub-agent reads its conversation in the same reader, its line carrying the transcript’s sign and opening apart; there the agent that started it sent the first message', async ({ page, people, projects, collection, shell, dashboard }) => {
  const { project, spices, jars } = await tally(people, projects, collection);
  await shell.open(at(project, spices));
  const { reader } = dashboard;
  const agent = reader.tools(reader.texts('Call 2'));
  await expect(dashboard.transcriptSign(agent)).toBeVisible();
  await expect(dashboard.transcriptSign(reader.tools(reader.texts('Call 1')))).toHaveCount(0);
  await agent.getByRole('button', { expanded: false }).click();
  await expect(agent.getByText('subagent_type: Explore')).toBeVisible();
  const entries = await page.evaluate(() => history.length);

  await agent.getByText('Find where the jars are counted', { exact: true }).click();

  await expect(reader.title).toHaveText('Explore · Find where the jars are counted');
  expect(page.url()).toContain(`it=conversation,${jars.id}`);
  expect(await page.evaluate(() => history.length)).toBe(entries);
  const task = reader.messages(reader.texts('Call 1'));
  await expect(reader.sender(task)).toHaveText('The agent that started it');
  await expect(reader.words(task)).toHaveText(OPENS);
});

test('A message a person sent in one of Pilot’s chats stands as theirs, their own words alone, with nothing over it, their name and their own avatar under it', async ({ people, projects, collection, shell, dashboard }) => {
  const { project, chat } = await tally(people, projects, collection);
  await shell.open(at(project, chat));
  const { reader } = dashboard;
  for (const [name, words, person, initials, colour] of [
    ['Call 1', 'Which spices run out first?', 'Ada Example', 'AE', '1'],
    ['Call 3', 'And which do we buy most?', 'Ben Example', 'BE', '2'],
  ] as const) {
    const message = reader.messages(reader.texts(name));
    await expect(message).toHaveCount(1);
    await expect(reader.words(message)).toHaveText(words);
    await expect(reader.sender(message)).toHaveCount(0);
    await expect(message.getByTestId('dashboard.reader.message.person')).toHaveText(person);
    const avatar = message.getByTitle(person, { exact: true });
    await expect(avatar).toHaveText(initials);
    await expect(avatar).toHaveAttribute('data-colour', colour);
  }
});

test('A tool that failed is told on the call that asked for it, by a sign on the rail and in words on the bar, its result in the danger colour; one that was denied by its event alone, and an API error in Claude Code’s own words', async ({ people, projects, collection, shell, dashboard }) => {
  const { recipes, bikes } = await owned(people, projects);
  // An errand of each kind of the weeks' (`backend/packages/pilot-scenario/src/pilot_scenario/weeks.py`, `_HAPPENED`), by its place among them.
  const errands = await collection.loadScenario('weeks', { 'recipe-box': recipes, 'bike-log': bikes });
  const [errored, denied, failed, saved] = [errands[6], errands[9], errands[10], errands[36]];
  const { reader } = dashboard;
  await shell.open(at(recipes, failed));
  await expect(reader.texts('Call 6')).toBeAttached();
  expect(await reader.signs(reader.line('Call 5'))).toEqual(['Tool error', 'Burnt']);
  expect(await reader.wrongs(reader.bar('Call 5'))).toEqual(['Tool error: Bash', expect.stringMatching(/^Burnt/)]);
  expect(await reader.signs(reader.line('Call 6'))).toEqual([]);
  const result = reader.results(reader.texts('Call 6'));
  await expect(result.locator('.rd-head')).toHaveText('ErrorBashpython tally.py');
  await expect(result).toContainText('Exit code 1');
  const danger = await reader.bar('Call 5').getByTestId('dashboard.reader.bar.wrong').first().evaluate((element) => getComputedStyle(element).color);
  await expect(result.locator('.error')).toHaveCSS('color', danger);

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

  // Its last call's request failed for good after it.
  await go(errored, 'Cook supper 4');
  const said = reader.texts('Call 6').getByTestId('dashboard.reader.said');
  await expect(said).toHaveText(new RegExp(`^Claude Code API Error: ${WORDS}`));
  await expect(said).toHaveCSS('color', danger);

  // What a tool gave is shown as written.
  await go(saved, 'Cook supper 19');
  await expect(reader.results(reader.texts('Call 4'))).toContainText('<persisted-output>');
});

test('A transcript’s text is data: HTML and a script stand as their text, an image as its name, a link that is not the web’s as its words, a terminal’s colours nowhere, and nothing in it is run or fetched', async ({ page, people, projects, collection, shell, dashboard }) => {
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
  await expect(page).not.toHaveTitle('Ridden');
  await expect(dashboard.reader.did.last()).toHaveText(/^Each ride has its day, its distance and its map/);
  expect(elsewhere).toEqual([]);
});

test.describe('The batches of a conversation’s texts', () => {
  /** Where the top of `name`'s call, or of a part of it, stands in the conversation's box. */
  const fromTop = (dashboard: DashboardPage, name: string, part = '.rd-bar') =>
    dashboard.reader.bar(name).evaluate((bar, selector) => {
      const [section, box] = [bar.closest('section')!, bar.closest('.rd-conversation')!];
      return section.querySelector(selector)!.getBoundingClientRect().top - box.getBoundingClientRect().top;
    }, part);

  /** Whether a place that stood at `stood` still does: to the pixel, a line's height being half of one. */
  const stands = (now: number, stood: number) => expect(Math.abs(now - stood)).toBeLessThanOrEqual(1);

  /** The id of the call named `name`. */
  const idOf = (dashboard: DashboardPage, name: string) => dashboard.reader.line(name).getAttribute('data-call');

  test('come with the one that holds the call opened at first, which stands at the top as the others come above it; a step to a call of another batch asks nothing', async ({ page, people, projects, collection, shell, dashboard, dashboardBounds }) => {
    await setDesktopViewport(page, { width: 1600, height: 420 });
    const { project, spices, jars } = await tally(people, projects, collection);
    await dashboardBounds.set({ batch: 2 });
    await shell.open(at(project, spices));
    const { reader } = dashboard;
    await expect(reader.conversation).toHaveAttribute('aria-busy', 'false');
    const fifth = await idOf(dashboard, 'Call 5');
    await dashboard.go(at(project, jars).replace(/^[^#]*/, ''));
    await expect(reader.title).toHaveText(/^Explore/);
    // Nothing of it is held any more, as at a first opening.
    await page.goto('about:blank');
    const read = batches(page, spices);
    await shell.open(at(project, spices, `&call=${fifth}`));
    await expect(reader.texts('Call 5')).toBeVisible();
    await expect(reader.conversation).toHaveAttribute('aria-busy', 'false');

    expect(read[0]).toBe('first');
    expect([...new Set(read)].sort()).toEqual(['0', '1', '3', 'first']);
    expect(await reader.selected()).toEqual({ lines: ['Call 5'], bars: ['Call 5'] });
    stands(await fromTop(dashboard, 'Call 5'), 0);
    // Its first result is of a call of the batch before.
    await expect(reader.results(reader.texts('Call 3'))).toHaveCount(1);

    const reads = dashboard.dashboardReads();
    await reader.line('Call 2').click();
    stands(await fromTop(dashboard, 'Call 2'), 0);
    expect(reads()).toEqual([]);
  });

  /** The row of the drawer's list that reads the conversation, or the call, of the key `key`. */
  const item = (dashboard: DashboardPage, page: Page, key: string) => dashboard.drawerItems.and(page.locator(`[data-key="${key}"]`));

  test('leave the place read where it is as they come: the block at the top, in the middle of a call whose first result comes with them', async ({ page, people, projects, collection, shell, dashboard, dashboardBounds }) => {
    await setDesktopViewport(page, { width: 1600, height: 420 });
    const { project } = await tally(people, projects, collection);
    await dashboardBounds.set({ batch: 2 });
    await shell.open(listed(project, 'call'));
    const { reader } = dashboard;
    await expect(dashboard.drawerNames.first()).toHaveText('Call 1');
    // The conversation's third call, those of its sub-agent among them in the list.
    const third = (await dashboard.drawerColumn('Conversation')).flatMap((name, index) => (name === 'Sort the spices' ? [index] : []))[2];
    await dashboard.settled();
    const restore = await slowNetwork(page, 1_000);
    await dashboard.drawerItems.nth(third).click();
    // The batch of the third and the fourth has come, and no other.
    await expect(reader.texts('Call 4')).toBeAttached();
    expect((await reader.selected()).bars).toEqual(['Call 3']);
    await expect(reader.texts('Call 2')).toHaveCount(0);
    await expect(reader.results(reader.texts('Call 3'))).toHaveCount(0);
    await reader.conversation.hover();
    await page.mouse.wheel(0, 40);
    await expect.poll(() => fromTop(dashboard, 'Call 3', '.rd-tool')).toBeLessThan(100);
    const stood = await fromTop(dashboard, 'Call 3', '.rd-tool');

    await expect(reader.conversation).toHaveAttribute('aria-busy', 'false');
    await restore();
    await expect(reader.results(reader.texts('Call 3'))).toHaveCount(1);
    stands(await fromTop(dashboard, 'Call 3', '.rd-tool'), stood);
  });

  test('still on their way leave a conversation opened anew at another call there, not where it was left in the tab', async ({ page, people, projects, collection, shell, dashboard, dashboardBounds }) => {
    await setDesktopViewport(page, { width: 1600, height: 420 });
    const { project, spices } = await tally(people, projects, collection);
    await dashboardBounds.set({ batch: 2 });
    await shell.open(listed(project, 'conversation'));
    const { reader } = dashboard;
    await expect(item(dashboard, page, spices.id)).toBeVisible();
    await dashboard.settled();
    const restore = await slowNetwork(page, 700);
    // Left as its first batch has come, further down, no other held.
    await item(dashboard, page, spices.id).click();
    await expect(reader.texts('Call 2')).toBeAttached();
    const third = await idOf(dashboard, 'Call 3');
    await reader.conversation.evaluate((box) => (box.scrollTop = 200));
    await expect.poll(() => dashboard.keptScroll('t1')).toMatchObject({ drawer: 200 });
    await expect(reader.texts('Call 3')).toHaveCount(0);
    await reader.back.click();
    await dashboard.drawerGrain.selectOption({ value: 'call' });
    await item(dashboard, page, third!).click();

    // The rest of them comes, more than once.
    await expect(reader.conversation).toHaveAttribute('aria-busy', 'false');
    await restore();
    expect((await reader.selected()).bars).toEqual(['Call 3']);
    stands(await fromTop(dashboard, 'Call 3'), 0);
  });

  test('are read again in place on the walk’s event, the same ones, what was opened standing open, the place read kept; and after a reload the tab come back to finds the place as they come', async ({
    page,
    people,
    projects,
    collection,
    shell,
    dashboard,
    dashboardBounds,
    deploymentSse,
  }) => {
    await setDesktopViewport(page, { width: 1600, height: 420 });
    const { handle, project, spices } = await tally(people, projects, collection);
    await dashboardBounds.set({ batch: 2 });
    await shell.open(at(project, spices));
    await deploymentSse.ensureConnected();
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
    const restore = await slowNetwork(page, 700);
    await dashboard.lineTabs.first().click();
    await expect(reader.texts('Call 6')).toBeAttached();
    await expect(reader.texts('Call 2')).toHaveCount(0);
    await expect(reader.conversation).toHaveAttribute('aria-busy', 'false');
    await restore();
    expect(await reader.scrollTop()).toBe(320);
    stands(await fromTop(dashboard, 'Call 2'), place);
  });

  test('that do not come say so under their calls, those that came standing, in the banner with its Retry; the rail says there what the labeller does', async ({ page, people, projects, collection, shell, dashboard, dashboardBounds }) => {
    const { project, spices } = await tally(people, projects, collection);
    await dashboardBounds.set({ batch: 4 });
    await shell.open(listed(project, 'conversation'));
    const { reader } = dashboard;
    const conversation = item(dashboard, page, spices.id);
    await expect(conversation).toBeVisible();
    await dashboard.settled();
    const restore = await slowNetwork(page, 1_000);
    await conversation.click();
    // Away before the second batch lands, so that the page holds the first alone.
    await expect(reader.texts('Call 4')).toBeAttached();
    await expect(reader.texts('Call 5')).toHaveCount(0);
    await reader.back.click();
    await restore();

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
