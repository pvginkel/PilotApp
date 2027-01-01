/**
 * A new version deployed: the app's page is loaded again by itself (`src/lib/config/new-version.ts`), alone in the shell's
 * frame and with no banner, once the reload takes nothing being typed in, a write on its way among it. What of a field holds it
 * is src/hooks/use-owed-reload.browser.test.tsx's.
 */

import type { Locator, Page } from '@playwright/test';
import { test, expect } from '../support/fixtures';
import { makeUnique, waitTestEvent } from '../support/helpers';
import type { DeploymentSseHelper } from '../support/helpers/deployment-sse';
import { holdAnswers } from '../support/network';
import type { UiStateTestEvent } from '@/lib/test/test-events';

const DECISION = 'Which tent for the trip?\n\n```decision id=D1\noptions:\n  - Dome\n  - Tunnel\n```\n';

type Hold = 'words' | 'write';

/**
 * The page's stream connected, its first version taken as the one it runs; the returned call
 * deploys a newer one.
 */
async function deployed(page: Page, backendUrl: string, deploymentSse: DeploymentSseHelper): Promise<() => Promise<void>> {
  const { requestId } = await deploymentSse.ensureConnected();
  const send = async (version: string) => {
    const response = await page.request.post(`${backendUrl}/api/projects/testing/deployments/version`, {
      data: { request_id: requestId, version },
    });
    expect(response.ok()).toBe(true);
  };
  const running = makeUnique('running');
  await send(running);
  await deploymentSse.waitForCurrentVersion(running);
  return () => send(makeUnique('newer'));
}

/** The reload held, for the reason given. */
function held(page: Page, hold: Hold): Promise<UiStateTestEvent> {
  return waitTestEvent<UiStateTestEvent>(page, 'ui_state', (event) => event.scope === 'deployment.reload' && event.metadata?.held === hold);
}

/** Marks what the page draws in `root`, which a page that is loaded again doesn't have. */
const mark = (root: Locator) => root.evaluate((element) => void (element.dataset.marked = ''));

test.describe('A new version', () => {
  test('reloads the page by itself, with no banner', { tag: ['@core', '@live'] }, async ({ page, backendUrl, people, shell, deploymentSse }) => {
    await people.signIn();
    await shell.open();
    const newer = await deployed(page, backendUrl, deploymentSse);
    await mark(shell.app);

    await newer();
    await expect(shell.app).not.toHaveAttribute('data-marked');
    await deploymentSse.ensureConnected();
    await expect(shell.app).toBeVisible();
    await expect(page.getByTestId('deployment.banner')).toHaveCount(0);
  });

  test('waits while a console holds words, then while their answer is on its way, and reloads once it is saved', { tag: '@wire' }, async ({
    page,
    backendUrl,
    people,
    projects,
    timeline,
    deploymentSse,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Half written'), members: [me.handle!] });
    const decision = await projects.place(id, { kind: 'decision', title: 'Which tent?', text: DECISION });
    await timeline.open(id);
    const { block } = timeline.item(decision);
    const newer = await deployed(page, backendUrl, deploymentSse);
    await mark(timeline.root);

    await block.other.click();
    await block.field.fill('Neither: the van');
    const holding = held(page, 'words');
    await newer();
    await holding;

    // The console closes on the block's Send, before the page has its answer's, which is held until the
    // page has said that the reload waits for it.
    const land = await holdAnswers(page, '/api/projects/ui/items/*/blocks/*/answer');
    await block.answerSend.click();
    await expect(block.console).toHaveCount(0);
    await held(page, 'write');
    await expect(timeline.root).toHaveAttribute('data-marked');
    await land();
    await expect(timeline.root).toBeVisible();
    await expect(timeline.root).not.toHaveAttribute('data-marked');
    expect((await projects.block(id, decision)).answer).toBe('Neither: the van');
  });
});
