/**
 * Create in the Environments popup on the real stack (F177.2, F177.10), on a new chat's page:
 * KubeCoder's recent repositories and its search listed; Create making an environment no client
 * manages, the view back on the default list, where it arrives as KubeCoder reports it; a press on a
 * repository ending the search under way; a refusal a toast in KubeCoder's words. The head's +, the
 * ways back, the empty lines, a failed read, the keys, the question and the new row scrolled into
 * view are src/components/environments/env-create.browser.test.tsx's, and when a search is read is
 * src/hooks/use-repo-search.test.ts's.
 *
 * The fake's repositories and its recent ones are the worker's, so the spec sets those it reads,
 * each repository named uniquely; the worker's fleet holds what its earlier specs left there.
 */

import type { Page, Request } from '@playwright/test';
import { askOf } from '../support/ask';
import { test, expect } from '../support/fixtures';
import { makeUnique, waitTestEvent } from '../support/helpers';

/** A unique repository of `owner`, `owner/<name>-<token>`. */
const repoOf = (owner: string, name: string) => `${owner}/${makeUnique(name)}`;

/** Creates the page sends from now on: each POST /api/projects/ui/environments's body. */
function creates(page: Page): unknown[] {
  const sent: unknown[] = [];
  page.on('request', (request: Request) => {
    if (request.method() === 'POST' && new URL(request.url()).pathname === '/api/projects/ui/environments') sent.push(request.postDataJSON());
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

/** The read of Create's repositories for `query` reaching `phase`: `loading`, or `aborted` as its answer is dropped. */
const listed = (page: Page, phase: 'loading' | 'aborted', query: string) =>
  waitTestEvent<{ scope: string; phase: string; metadata?: { query?: string } }>(
    page,
    'list_loading',
    (event) => event.scope === 'envs.create.repositories' && event.phase === phase && event.metadata?.query === query,
  );

test.describe("The popup's Create", () => {
  test('Create makes an environment no client manages, the view back on the default list, where it arrives as KubeCoder reports it, its repository the latest; a press on a repository ends the search, and a refusal is a toast, the question standing', { tag: ['@core', '@wire'] }, async ({
    people,
    controller,
    chatScreen,
    toastHelper,
    page,
  }) => {
    await people.signIn();
    const repo = repoOf('zz', 'Created');
    // An owner KubeCoder creates no environment for.
    const outside = makeUnique('owner').toLowerCase();
    const older = `${outside}/Older`;
    await controller.notWhitelisted(outside);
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
    const answer = page.waitForResponse((response) => response.request().method() === 'POST' && new URL(response.url()).pathname === '/api/projects/ui/environments');
    await ask.yes.click();
    const { env_id: id } = (await (await answer).json()) as { env_id: string };
    await done;

    await expect(popup.create).toHaveCount(0);
    // The default list: its swap is the eye.
    await expect(popup.swap).toHaveAttribute('title', 'Show hidden environments');
    await expect(popup.env(id)).toBeVisible();
    await expect(popup.env(id).getByTestId('chats.envs.popup.env.name')).toHaveText(id);
    await expect(popup.env(id).getByTestId('chats.envs.popup.env.badge')).toHaveCount(0);
    await toastHelper.expectNoToast();

    // Esc goes back to the list, the popup open; KubeCoder's recent ones put it first.
    await popup.plus.click();
    await expect(popup.create).toBeVisible();
    await page.keyboard.press('Escape');
    await expect(popup.create).toHaveCount(0);
    await expect(popup.env(id)).toBeVisible();
    await popup.plus.click();
    await expect.poll(() => popup.repoNames()).toEqual([repo, older]);

    // A search still under way as one is pressed answers nothing: the question stands over the rows.
    await controller.holdSearch('zz');
    const held = listed(page, 'loading', 'zz');
    await popup.createFind.fill('zz');
    await held;
    await popup.repo(older).click();
    const dropped = listed(page, 'aborted', 'zz');
    await controller.holdSearch('zz', false);
    await dropped;
    await expect(ask.head).toHaveText(`Create an environment for ${older}?`);
    expect(await popup.repoNames()).toEqual([repo, older]);

    // Refused, the question stands.
    const refused = formEvent(page, older, 'error');
    await ask.yes.click();
    await refused;
    await toastHelper.waitForToastWithText(`The environment was not created — namespace '${outside}' is not whitelisted`);
    await expect(ask.yes).toBeEnabled();
    expect(sent).toEqual([{ repo }, { repo: older }]);

    // The worker's later specs meet the list as long as before.
    await controller.removeEnvironment(id);
  });
});
