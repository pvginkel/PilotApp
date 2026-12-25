/**
 * An environment's VS Code at `/code/<environment id>` of Pilot's origin (F194), through the
 * worker's own editors' proxy to a fake editor: its page and its WebSocket; Pilot's cookies and the
 * gate's token, which go only where they must; a script of the editor's page, which calls Pilot's
 * API as Pilot's own does; and the one line of Pilot's that answers where an editor cannot. The
 * workers' proxies check no sign-in, as their backends do not, so the line for whoever is not signed
 * in comes from one more proxy, whose check is on.
 */

import type { BrowserContext, Page, Response } from '@playwright/test';
import { startCodeProxy, FAKE_EDITOR_TOKEN } from '../support/code-proxy';
import { expect, test } from '../support/fixtures';
import { expectConsoleError } from '../support/helpers';
import { startFrontend } from '../support/process/servers';

/** Pilot's sign-in, the cookie every request to its origin carries (docs/sign-in.md). */
const SIGN_IN = 'access_token';

/** The names of the cookies in a `Cookie` header's lines. */
const cookieNames = (lines: string[]) => lines.flatMap((line) => line.split('; ')).map((cookie) => cookie.split('=')[0]);

/** VS Code's own cookies in the browser, each with its path. */
async function editorCookies(context: BrowserContext): Promise<{ name: string; path: string; value: string }[]> {
  return (await context.cookies()).filter(({ name }) => name.startsWith('vscode-')).map(({ name, path, value }) => ({ name, path, value }));
}

/** Everything `response` brought the browser: its address, its headers and, where it has one, its body. */
async function brought(response: Response): Promise<string> {
  const body = response.status() === 200 ? await response.text() : '';
  return [response.url(), JSON.stringify(await response.headersArray()), body].join('\n');
}

/** A call of Pilot's API by a script of the page's own: its status and its answer. */
function call(page: Page, method: string, path: string, body?: unknown): Promise<{ status: number; answer: unknown }> {
  return page.evaluate(
    async ([method, path, body]) => {
      const response = await fetch(path, { method, body, headers: { 'Content-Type': 'application/json' } });
      return { status: response.status, answer: await response.json() };
    },
    [method, path, body === undefined ? undefined : JSON.stringify(body)] as const,
  );
}

test.describe("An environment's editor", () => {
  test('opens at /code/<environment id>, its page and its WebSocket', { tag: '@core' }, async ({ editors, page }) => {
    const { id, path } = await editors.running();

    const response = await page.goto(path);

    expect(response!.status()).toBe(200);
    await expect(page).toHaveTitle(`${id} - Fake editor`);
    await expect(editors.environment).toHaveText(id);
    await expect(editors.socket).toHaveText('open');
    await editors.message.fill('Hello over the WebSocket');
    await editors.send.click();
    await expect(editors.echoes).toHaveText(['Hello over the WebSocket']);
  });

  test('gets none of Pilot’s cookies and none of another editor’s, and no token reaches the browser', async ({ context, editors, page, people }) => {
    await people.signIn();
    const signIn = (await context.cookies()).find(({ name }) => name === SIGN_IN)!;
    const first = await editors.running();
    const second = await editors.running();
    // Read as they come: the browser drops a page's bodies as it leaves the page.
    const answers: Promise<string>[] = [];
    page.on('response', (response) => answers.push(brought(response)));

    // Each twice, the second time with the cookies the first set.
    for (const { id, path } of [first, second, first, second]) {
      await page.goto(path);
      await expect(editors.environment).toHaveText(id);
      await expect(editors.socket).toHaveText('open');
    }

    // Each editor's cookies are its own path's.
    const cookies = await editorCookies(context);
    expect(cookies.map(({ name, path }) => `${name} ${path}`).sort()).toEqual(
      [first, second].flatMap(({ path }) => [`vscode-cli-secret-half ${path}`, `vscode-secret-key-path ${path}`]).sort(),
    );
    for (const editor of [first, second]) {
      const arrived = await editors.arrivals(editor);
      const lines = arrived.flatMap(({ header }) => header.Cookie ?? []);
      expect(arrived.every(({ admitted }) => admitted)).toBe(true);
      expect(new Set(cookieNames(lines))).toEqual(new Set(['vscode-cli-secret-half', 'vscode-secret-key-path']));
      expect(JSON.stringify(arrived)).not.toContain(signIn.value);
      const halves = cookies.filter(({ name }) => name === 'vscode-cli-secret-half');
      expect(lines.join('\n')).toContain(halves.find(({ path }) => path === editor.path)!.value);
      expect(lines.join('\n')).not.toContain(halves.find(({ path }) => path !== editor.path)!.value);
    }

    // The gate's token, which every arrival was admitted by, is in nothing the browser holds or was sent.
    expect(answers.length).toBeGreaterThanOrEqual(8);
    for (const answer of await Promise.all(answers)) expect(answer).not.toContain(FAKE_EDITOR_TOKEN);
    expect(JSON.stringify(await context.storageState())).not.toContain(FAKE_EDITOR_TOKEN);
  });

  test('runs its scripts as Pilot’s page does: they call Pilot’s API with the person’s sign-in', async ({ editors, page, people, shell }) => {
    const person = await people.signIn();
    await shell.open('/profile');
    const pilots = await call(page, 'GET', '/api/people/self');
    expect(pilots).toEqual({ status: 200, answer: expect.objectContaining({ handle: person.handle }) });
    const { path } = await editors.running();
    await page.goto(path);

    const asked = page.waitForRequest('**/api/people/self');
    expect(await call(page, 'GET', '/api/people/self')).toEqual(pilots);
    expect(cookieNames([(await (await asked).allHeaders()).cookie])).toEqual([SIGN_IN]);

    const switched = await call(page, 'PUT', '/api/people/self/alarms', { alarms: false });
    expect(switched).toEqual({ status: 200, answer: expect.objectContaining({ handle: person.handle, alarms: false }) });
  });
});

test.describe('An editor that cannot answer', () => {
  test('is one line where no environment of the fleet has the id', async ({ page }) => {
    const response = await page.goto('/code/example-nowhere');

    expect(response!.status()).toBe(404);
    await expect(page.locator('body')).toHaveText('example-nowhere is not in the fleet.');
  });

  test('is one line where it does not run, and where its environment is stopped', async ({ controller, editors, page }) => {
    const none = await editors.none();
    const stopped = await editors.running();
    await controller.setStatus(stopped.id, 'stopped');
    await expectConsoleError(page, /status of 504/);

    for (const { name, path } of [none, stopped]) {
      const response = await page.goto(path);
      expect(response!.status()).toBe(504);
      await expect(page.locator('body')).toHaveText(`VS Code in ${name} does not answer.`);
    }
  });
});

test.describe('An editor for someone not signed in', () => {
  test('is the sign-in line, whose Open Pilot opens the home in the whole window, out of a frame', async ({ appLogs, backendUrl, frontendLogs, page, people, shell }) => {
    // Nothing answers as Keycloak, so this proxy has no key to check a sign-in by and refuses everyone.
    const { workerIndex } = test.info();
    const signIn = { issuerUrl: 'http://127.0.0.1:9/realms/example', siteUrl: 'http://127.0.0.1' };
    const proxy = await startCodeProxy({ workerIndex, backendUrl, logs: appLogs, signIn });
    const frontend = await startFrontend({ workerIndex, backendUrl, logs: frontendLogs, env: { CODE_PROXY_URL: proxy.url } }).catch(
      async (error: unknown) => {
        await proxy.dispose();
        throw error;
      },
    );

    try {
      await people.signIn();
      const response = await page.goto(`${frontend.url}/code/example-environment`);
      expect(response!.status()).toBe(401);
      await expect(page.locator('body')).toHaveText('Sign in to Pilot to open VS Code. Open Pilot');

      await page.goto(`${frontend.url}/profile`);
      await page.evaluate(() => document.body.append(Object.assign(document.createElement('iframe'), { src: '/code/example-environment' })));
      await page.frameLocator('iframe').getByRole('link', { name: 'Open Pilot' }).click();
      // The home goes on to the first project there is, one of the worker's earlier specs'.
      await expect(page).toHaveURL((url) => url.origin === frontend.url && /^\/(projects\/.+)?$/.test(url.pathname));
      await expect(page.locator('iframe')).toHaveCount(0);
      await expect(shell.topBar).toBeVisible();
    } finally {
      // The page off the frontend first: a read it has under way would fail in its console.
      await page.goto('about:blank');
      await frontend.dispose();
      await proxy.dispose();
    }
  });
});
