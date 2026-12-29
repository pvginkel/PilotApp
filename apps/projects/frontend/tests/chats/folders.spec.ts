/**
 * The environment picker's folder screen and the start at the folder's pick on the real stack (F176.6
 * to F176.9): a pick of an environment on New chat's picker reads its folders from the server at once,
 * whatever its status, and starts nothing; nor does leaving the screen, or a stream that comes up
 * again while it shows. The pick of a folder is Pilot's start for a person, of an environment that runs
 * already too, which stamps its use (POST /api/projects/ui/environments/<env_id>/start; the backend
 * suite pins the stamp), and stands under "New chat". A read fails at once in the server's words while
 * the controller does not answer. The screen itself, its skeleton rows, its keys and its failure's line
 * are src/components/environments/env-picker-folders.browser.test.tsx's, and the pick's line, with the
 * one folder taken at once, src/components/chats/chat-screen-line.browser.test.tsx's.
 *
 * The worker's fleet holds what its earlier specs left there, so a spec names its environments
 * uniquely.
 */

import type { Page, Request } from '@playwright/test';
import { apiParts } from '../support/api-routes';
import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';

/** A unique id for a spec's environment, lower-case. */
const envId = () => makeUnique('env').toLowerCase();

/** The path of Pilot's start for a person of the environment. */
const startPath = (id: string) => `/api/projects/ui/environments/${id}/start`;

/** The environments whose start the page asks from now on, in order. */
function starts(page: Page): string[] {
  const asked: string[] = [];
  const startOf = apiParts('/api/projects/ui/environments/*/start');
  page.on('request', (request: Request) => {
    if (request.method() === 'POST') asked.push(...(startOf(new URL(request.url()).pathname) ?? []));
  });
  return asked;
}

/** The answer to the start of the environment that `act` sets off. */
async function startAnswered(page: Page, id: string, act: () => Promise<void>): Promise<{ env_id: string; state: string }> {
  const answer = page.waitForResponse((response) => response.request().method() === 'POST' && new URL(response.url()).pathname === startPath(id));
  await act();
  return (await (await answer).json()) as { env_id: string; state: string };
}

test.describe('The folder screen', () => {
  test("a running environment's pick reads its folders by the cwd rule and starts nothing; a press picks one, which starts it", { tag: ['@core', '@wire'] }, async ({
    people,
    controller,
    chatScreen,
    page,
  }) => {
    await people.signIn();
    const id = envId();
    await controller.addEnvironment(id, 'example/Example', { name: `${id}-Named` });
    await controller.setFolders(id, ['Example', 'Example/bot', '/opt/tools']);
    await chatScreen.open();
    const picker = chatScreen.picker;
    const asked = starts(page);

    await picker.env(id).click();

    // Each by the cwd rule, on the paths the server read.
    await expect(picker.folderRows).toHaveText(['Example', 'Example/bot', '/opt/tools']);
    expect(asked).toEqual([]);

    // A press picks the environment with the folder: the page form gone, the pick under "New chat", its start asked.
    expect(await startAnswered(page, id, () => picker.folder('/work/Example/bot').click())).toMatchObject({ env_id: id, state: 'running' });
    await expect(picker.root).toHaveCount(0);
    await expect(chatScreen.lineEnv).toHaveText(`${id}-Named`);
    await expect(chatScreen.lineFolder).toHaveText('Example/bot');
    expect(asked).toEqual([id]);
  });

  test('a stream that comes up again while the screen shows, and the arrow back to the list, start nothing', { tag: '@live' }, async ({
    people,
    controller,
    chatScreen,
    outage,
    deploymentSse,
    page,
  }) => {
    await people.signIn();
    const id = envId();
    await controller.addEnvironment(id, 'example/Example', { name: id, status: 'stopped' });
    await controller.setFolders(id, ['Example', 'ExampleSpecs']);
    await controller.holdFolders(id);
    await chatScreen.open();
    await deploymentSse.ensureConnected();
    const picker = chatScreen.picker;
    const asked = starts(page);

    await picker.env(id).click();
    await expect(picker.skeleton).toHaveCount(2);
    await outage.drop();
    await expect.poll(async () => (await deploymentSse.getStatus()).isConnected).toBe(false);
    await outage.end();
    await expect.poll(async () => (await deploymentSse.getStatus()).isConnected).toBe(true);
    await controller.holdFolders(id, false);
    await expect(picker.folderRows).toHaveText(['Example', 'ExampleSpecs']);

    await picker.back.click();
    await expect(picker.title).toHaveText('Environment');
    await expect(picker.find).toBeFocused();
    expect(asked).toEqual([]);
    expect(await controller.status(id)).toBe('stopped');
  });

  test('while the controller does not answer, a pick fails at once in those words', { tag: '@wire' }, async ({ people, controller, chatScreen, deploymentSse }) => {
    await people.signIn();
    const id = envId();
    await controller.addEnvironment(id, 'example/Example', { name: id });
    await chatScreen.open();
    // The stream is up before the spec sets off an event (PW-5).
    await deploymentSse.ensureConnected();
    await expect(chatScreen.picker.env(id)).toBeVisible();

    await controller.outage(true);
    await chatScreen.picker.env(id).click();
    await expect(chatScreen.picker.failed).toHaveText('Failed: the controller does not answer');
  });
});
