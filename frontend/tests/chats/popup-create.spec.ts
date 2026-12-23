/**
 * Create in the Environments popup (F177.2, F177.10), on a new chat's page: the head's +, pressed
 * while Create's view stands in the list's place; KubeCoder's recent repositories and its search,
 * their timing, empty lines, failed read and keys; a press asking "Create an environment for
 * <repo>?" in the one question, Create making an environment no client manages, the view back on
 * the default list and the new environment scrolled into view as KubeCoder reports it; a refusal a
 * toast.
 *
 * The fake's repositories and its recent ones are the worker's, so each spec sets those it reads,
 * each repository named uniquely; the worker's fleet holds what its earlier specs left there.
 */

import type { Page, Request } from '@playwright/test';
import { askOf } from '../support/ask';
import { test, expect } from '../support/fixtures';
import { makeUnique, waitTestEvent } from '../support/helpers';

const PHONE = { width: 390, height: 844 };
const REPOSITORIES = '/api/environments/repositories';

/** A unique repository of `owner`, `owner/<name>-<token>`. */
const repoOf = (owner: string, name: string) => `${owner}/${makeUnique(name)}`;

/** The text of each read of Create's repositories the page sends from now on, '' for the recent ones. */
function reads(page: Page): string[] {
  const sent: string[] = [];
  page.on('request', (request: Request) => {
    const url = new URL(request.url());
    if (request.method() === 'GET' && url.pathname === REPOSITORIES) sent.push(url.searchParams.get('q') ?? '');
  });
  return sent;
}

/** Creates the page sends from now on: each POST /api/environments's body. */
function creates(page: Page): unknown[] {
  const sent: unknown[] = [];
  page.on('request', (request: Request) => {
    if (request.method() === 'POST' && new URL(request.url()).pathname === '/api/environments') sent.push(request.postDataJSON());
  });
  return sent;
}

/** Create's form event on the repository, `success` or `error`. */
const formEvent = (page: Page, repo: string, phase: 'success' | 'error') =>
  waitTestEvent<{ formId: string; phase: string; fields?: { repo?: string } }>(
    page,
    'form',
    (event) => event.formId === 'envs.create' && event.phase === phase && event.fields?.repo === repo,
  );

/** The read of Create's repositories for `query` reaching `phase`: `loading`, `ready` or `aborted`. */
const listed = (page: Page, phase: 'loading' | 'ready' | 'aborted', query: string) =>
  waitTestEvent<{ scope: string; phase: string; metadata?: { query?: string } }>(
    page,
    'list_loading',
    (event) => event.scope === 'envs.create.repositories' && event.phase === phase && event.metadata?.query === query,
  );

test.describe("The popup's Create", () => {
  test("the head's +, between the eye and Help, swaps the list for Create's view, pressed while it shows; the +, its arrow, Esc and the eye go back to a list", async ({
    people,
    controller,
    chatScreen,
    page,
  }) => {
    await people.signIn();
    const recent = [repoOf('example', 'Recent'), repoOf('example', 'Older'), repoOf('other', 'Oldest')];
    await controller.recentRepositories(recent);
    await chatScreen.open();
    await chatScreen.list.envs.click();
    const popup = chatScreen.popup;
    await expect(popup.body).toBeVisible();

    const head = page.getByTestId('chats.envs.popup.head');
    expect(await head.locator('button, a').evaluateAll((acts) => acts.map((act) => act.getAttribute('data-testid')))).toEqual([
      'chats.envs.popup.swap',
      'chats.envs.popup.plus',
      'chats.envs.popup.help',
      'chats.envs.popup.close',
    ]);
    await expect(popup.plus).toHaveAttribute('title', 'Create Environment');
    await expect(popup.plus).toHaveAccessibleName('Create Environment');
    await expect(popup.plus).toHaveAttribute('aria-pressed', 'false');

    await popup.plus.click();
    await expect(popup.create).toBeVisible();
    await expect(popup.body).toBeHidden();
    await expect(popup.plus).toHaveAttribute('aria-pressed', 'true');
    await expect(popup.plus).toHaveClass(/\bon\b/);
    await expect(popup.create).toContainText('Create an environment');
    await expect(popup.createBack).toHaveAttribute('title', 'Back to the environments');
    await expect(popup.createFind).toBeFocused();
    await expect(popup.createFind).toHaveAttribute('placeholder', 'Pick a recent repository, or type to search');
    await expect.poll(() => popup.repoNames()).toEqual(recent);
    await expect(popup.highlightedRepo()).toHaveAttribute('data-repo', recent[0]);

    // The + again.
    await popup.plus.click();
    await expect(popup.create).toHaveCount(0);
    await expect(popup.body).toBeVisible();
    await expect(popup.plus).toHaveAttribute('aria-pressed', 'false');

    // Its arrow, the popup taking the focus.
    await popup.plus.click();
    await popup.createBack.click();
    await expect(popup.create).toHaveCount(0);
    await expect(popup.body).toBeVisible();
    await expect(popup.root).toBeFocused();

    // Esc in its field goes back, and leaves the popup open; a second Esc closes it.
    await popup.plus.click();
    await expect(popup.createFind).toBeFocused();
    await page.keyboard.press('Escape');
    await expect(popup.create).toHaveCount(0);
    await expect(popup.root).toBeFocused();
    await page.keyboard.press('Escape');
    await expect(popup.root).toHaveCount(0);

    // The eye shows the hidden list; opened again, the popup is on the default list.
    await chatScreen.list.envs.click();
    await popup.plus.click();
    await popup.swap.click();
    await expect(popup.create).toHaveCount(0);
    await expect(popup.description).toHaveText('hidden');
    await popup.close.click();
    await chatScreen.list.envs.click();
    await expect(popup.body).toBeVisible();
    await expect(popup.create).toHaveCount(0);
    await expect(popup.plus).toHaveAttribute('aria-pressed', 'false');
  });

  test('with nothing typed the recent repositories, typed the search, trimmed; each with its line where it has none', async ({
    people,
    controller,
    chatScreen,
  }) => {
    await people.signIn();
    const owner = makeUnique('owner').toLowerCase();
    const [alpha, alpine, album] = [`${owner}/Alpha`, `${owner}/Alpine`, `${owner}/Album`];
    await controller.recentRepositories([]);
    await controller.repositories([alpha, alpine, album]);
    await chatScreen.open();
    await chatScreen.list.envs.click();
    const popup = chatScreen.popup;
    await popup.plus.click();

    await expect(popup.reposNone).toHaveText('No repository has been used yet — type to search.');
    await expect(popup.repos).toHaveCount(0);

    await popup.createFind.fill(`  ${owner} alp  `);
    await expect.poll(() => popup.repoNames()).toEqual([alpha, alpine]);
    await expect(popup.reposNone).toHaveCount(0);
    await expect(popup.highlightedRepo()).toHaveAttribute('data-repo', alpha);

    await popup.createFind.fill(`${owner} zz`);
    await expect(popup.reposNone).toHaveText(`No repository matches “${owner} zz”.`);
    await expect(popup.repos).toHaveCount(0);

    // Cleared, the recent ones again.
    await popup.createFind.fill(' ');
    await expect(popup.reposNone).toHaveText('No repository has been used yet — type to search.');
  });

  test('the search is read once the keys stop, the whole text in one read; the last answer stands while a read runs, and one later typing overtook is dropped', async ({
    people,
    controller,
    chatScreen,
    page,
  }) => {
    await people.signIn();
    const owner = makeUnique('owner').toLowerCase();
    const [alpha, alpine, album] = [`${owner}/Alpha`, `${owner}/Alpine`, `${owner}/Album`];
    const recent = [repoOf('example', 'Recent')];
    await controller.recentRepositories(recent);
    await controller.repositories([alpha, alpine, album]);
    await chatScreen.open();
    await chatScreen.list.envs.click();
    const popup = chatScreen.popup;
    await popup.plus.click();
    await expect.poll(() => popup.repoNames()).toEqual(recent);
    const sent = reads(page);

    // Typed in one go: one read, of the whole text.
    const al = listed(page, 'ready', `${owner} al`);
    await popup.createFind.pressSequentially(`${owner} al`);
    await al;
    await expect.poll(() => popup.repoNames()).toEqual([alpha, alpine, album]);
    expect(sent).toEqual([`${owner} al`]);

    // A read held: the last answer stands under it.
    await controller.holdSearch(`${owner} alb`);
    const held = listed(page, 'loading', `${owner} alb`);
    await popup.createFind.pressSequentially('b');
    await held;
    expect(await popup.repoNames()).toEqual([alpha, alpine, album]);

    // Later typing overtakes it: its answer, landing after the later one's, is dropped. The text is
    // changed in one action, so that no read of a text between goes out whatever the worker's load.
    const alp = listed(page, 'ready', `${owner} alp`);
    await popup.createFind.fill(`${owner} alp`);
    await alp;
    await expect.poll(() => popup.repoNames()).toEqual([alpha, alpine]);
    const dropped = listed(page, 'aborted', `${owner} alb`);
    await controller.holdSearch(`${owner} alb`, false);
    await dropped;
    expect(await popup.repoNames()).toEqual([alpha, alpine]);
    expect(sent).toEqual([`${owner} al`, `${owner} alb`, `${owner} alp`]);
  });

  test('a press on a repository ends the search, as KubeCoder hides its picker: a read under way answers nothing, the question standing over the rows', async ({
    people,
    controller,
    chatScreen,
    page,
  }) => {
    await people.signIn();
    const owner = makeUnique('owner').toLowerCase();
    const recent = [repoOf('example', 'Recent')];
    await controller.recentRepositories(recent);
    await controller.repositories([`${owner}/Alpha`]);
    await chatScreen.open();
    await chatScreen.list.envs.click();
    const popup = chatScreen.popup;
    await popup.plus.click();
    await expect.poll(() => popup.repoNames()).toEqual(recent);

    await controller.holdSearch(`${owner} al`);
    const held = listed(page, 'loading', `${owner} al`);
    await popup.createFind.pressSequentially(`${owner} al`);
    await held;
    const ask = askOf(page, 'chats.envs.popup.create.repo.ask');
    await popup.repo(recent[0]).click();
    await expect(ask.head).toHaveText(`Create an environment for ${recent[0]}?`);

    const dropped = listed(page, 'aborted', `${owner} al`);
    await controller.holdSearch(`${owner} al`, false);
    await dropped;
    await expect(ask.head).toHaveText(`Create an environment for ${recent[0]}?`);
    expect(await popup.repoNames()).toEqual(recent);
  });

  test('↓ and ↑ move over the repositories, round their ends; Enter asks for the one highlighted, its head alone, Create in the primary; Cancel sends nothing, and Esc goes back', async ({
    people,
    controller,
    chatScreen,
    page,
  }) => {
    await people.signIn();
    const recent = [repoOf('example', 'First'), repoOf('example', 'Second'), repoOf('example', 'Third')];
    await controller.recentRepositories(recent);
    await chatScreen.open();
    await chatScreen.list.envs.click();
    const popup = chatScreen.popup;
    const sent = creates(page);
    await popup.plus.click();
    await expect.poll(() => popup.repoNames()).toEqual(recent);

    await expect(popup.highlightedRepo()).toHaveAttribute('data-repo', recent[0]);
    await page.keyboard.press('ArrowDown');
    await expect(popup.highlightedRepo()).toHaveAttribute('data-repo', recent[1]);
    await page.keyboard.press('ArrowDown');
    await page.keyboard.press('ArrowDown');
    await expect(popup.highlightedRepo()).toHaveAttribute('data-repo', recent[0]);
    await page.keyboard.press('ArrowUp');
    await expect(popup.highlightedRepo()).toHaveAttribute('data-repo', recent[2]);
    await expect(popup.highlightedRepo()).toHaveAttribute('aria-selected', 'true');

    const ask = askOf(page, 'chats.envs.popup.create.repo.ask');
    await page.keyboard.press('Enter');
    await expect(ask.root).toHaveAttribute('role', 'dialog');
    await expect(ask.head).toHaveText(`Create an environment for ${recent[2]}?`);
    await expect(ask.lines).toHaveCount(0);
    await expect(ask.yes).toHaveText('Create');
    await expect(ask.yes).toHaveClass(/\bbtn-primary\b/);
    await expect(ask.yes).toHaveAttribute('title', `Create an environment for ${recent[2]}`);
    await expect(ask.cancel).toBeFocused();
    await expect(popup.repo(recent[2])).toHaveClass(/\basking\b/);

    await ask.cancel.click();
    await expect(ask.root).toHaveCount(0);
    await expect(popup.repo(recent[2])).toBeFocused();
    await page.keyboard.press('Escape');
    await expect(popup.create).toHaveCount(0);
    await expect(popup.root).toBeVisible();

    // A press asks too.
    await popup.plus.click();
    await popup.repo(recent[1]).click();
    await expect(ask.head).toHaveText(`Create an environment for ${recent[1]}?`);
    await ask.layer.click({ position: { x: 5, y: 5 } });
    await expect(ask.root).toHaveCount(0);
    await expect(popup.create).toBeVisible();
    expect(sent).toEqual([]);
  });

  test('Create makes an environment no client manages: the view back on the default list, the new environment arriving as KubeCoder reports it, scrolled into view', { tag: '@core' }, async ({
    people,
    controller,
    chatScreen,
    toastHelper,
    page,
  }) => {
    await people.signIn();
    // Rows enough for the list to scroll; the new environment's id, its label, sorts after them.
    const rows = Array.from({ length: 24 }, () => makeUnique('env').toLowerCase());
    for (const row of rows) await controller.addEnvironment(row, 'example/Example', { name: null });
    const repo = repoOf('zz', 'Created');
    const older = repoOf('example', 'Older');
    await controller.recentRepositories([older]);
    await controller.repositories([repo]);
    await chatScreen.open();
    await chatScreen.list.envs.click();
    const popup = chatScreen.popup;
    await popup.swap.click();
    const sent = creates(page);
    await popup.plus.click();
    await popup.createFind.fill(repo.split('/')[1]);
    await expect.poll(() => popup.repoNames()).toEqual([repo]);

    const ask = askOf(page, 'chats.envs.popup.create.repo.ask');
    await popup.repo(repo).click();
    const done = formEvent(page, repo, 'success');
    const answer = page.waitForResponse((response) => response.request().method() === 'POST' && new URL(response.url()).pathname === '/api/environments');
    await ask.yes.click();
    const { env_id: id } = (await (await answer).json()) as { env_id: string };
    await done;
    expect(sent).toEqual([{ repo }]);

    await expect(ask.root).toHaveCount(0);
    await expect(popup.create).toHaveCount(0);
    // The default list: its swap is the eye.
    await expect(popup.swap).toHaveAttribute('title', 'Show hidden environments');
    await expect(popup.env(id)).toBeInViewport();
    await expect(popup.env(id).getByTestId('chats.envs.popup.env.name')).toHaveText(id);
    await expect(popup.env(id).getByTestId('chats.envs.popup.env.badge')).toHaveCount(0);
    expect(await popup.ids()).toContain(id);
    await expect(popup.root).toBeFocused();
    await toastHelper.expectNoToast();

    // KubeCoder's recent ones put it first.
    await popup.plus.click();
    await expect.poll(() => popup.repoNames()).toEqual([repo, older]);

    // The worker's later specs meet the list as long as before.
    for (const row of [...rows, id]) await controller.removeEnvironment(row);
  });

  test('a create KubeCoder refuses is a toast, "The environment was not created — <cause>", the question standing', async ({
    people,
    controller,
    chatScreen,
    toastHelper,
    page,
  }) => {
    await people.signIn();
    const owner = makeUnique('owner').toLowerCase();
    const repo = `${owner}/Refused`;
    await controller.notWhitelisted(owner);
    await controller.recentRepositories([repo]);
    await chatScreen.open();
    await chatScreen.list.envs.click();
    const popup = chatScreen.popup;
    await popup.plus.click();

    const ask = askOf(page, 'chats.envs.popup.create.repo.ask');
    await popup.repo(repo).click();
    const refused = formEvent(page, repo, 'error');
    await ask.yes.click();
    await refused;
    await toastHelper.waitForToastWithText(`The environment was not created — namespace '${owner}' is not whitelisted`);
    await expect(ask.root).toBeVisible();
    await expect(ask.yes).toBeEnabled();
    await expect(popup.create).toBeVisible();
    await ask.cancel.click();
    await expect(ask.root).toHaveCount(0);
  });

  test('a read that fails says "Repositories could not be read — <cause>", in the controller\'s words', async ({ people, controller, chatScreen }) => {
    await people.signIn();
    await controller.recentRepositories([repoOf('example', 'Recent')]);
    await chatScreen.open();
    await chatScreen.list.envs.click();
    const popup = chatScreen.popup;
    await popup.plus.click();
    await expect(popup.repos).toHaveCount(1);

    await controller.githubUnreachable();
    await popup.createFind.fill('example');
    await expect(popup.reposFailed).toHaveText('Repositories could not be read — GitHub could not be reached — no whitelisted namespace could be enumerated');
    await expect(popup.repos).toHaveCount(0);

    await controller.outage(true);
    await popup.createFind.fill('');
    await expect(popup.reposFailed).toHaveText('Repositories could not be read — the controller does not answer');
  });
});

test.describe("The popup's Create on a phone", () => {
  test.use({ viewport: PHONE, hasTouch: true });

  test("the head's + puts the pick in the screen's body", async ({ people, controller, chatScreen }) => {
    await people.signIn();
    const recent = [repoOf('example', 'Recent')];
    await controller.recentRepositories(recent);
    await chatScreen.open();
    await chatScreen.list.envs.click();
    const popup = chatScreen.popup;
    await popup.plus.click();
    await expect(popup.create).toBeVisible();
    await expect.poll(() => popup.repoNames()).toEqual(recent);
    const [sheet, view] = [(await popup.root.boundingBox())!, (await popup.create.boundingBox())!];
    expect(view.x).toBeGreaterThanOrEqual(sheet.x);
    expect(view.x + view.width).toBeLessThanOrEqual(sheet.x + sheet.width);
    await popup.createBack.click();
    await expect(popup.body).toBeVisible();
  });
});
