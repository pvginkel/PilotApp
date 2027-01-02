/**
 * A newer version of the app than the page that is open: the shell loads the app's frame again, alone and once, as the
 * page asks for it (src/lib/own-version.ts), and not while that would take a console's words, a write on its way, by a
 * press or by none (src/lib/saving.ts), or the keys of somebody who types. What of a page holds a reload back, and when it
 * is looked at, is Core's suite's, and when the page looks for a newer version src/lib/own-version.test.ts's.
 */

import type { Locator, Page, Request, Response } from '@playwright/test';
import { isRequestTo } from '../support/api-routes';
import { test, expect } from '../support/fixtures';
import type { Outage } from '../support/connection';
import { topPage } from '../support/framed-page';
import type { Hearing } from '../support/hearing';
import { expectConsoleError, makeUnique, waitTestEvent } from '../support/helpers';
import { holdAnswers, noServer } from '../support/network';
import { VERSION } from '../support/page-server';
import { projectAddress } from '../support/projects';
import type { UiStateTestEvent } from '@/lib/test/test-events';

const DECISION = 'Which tent for the trip?\n\n```decision id=D1\noptions:\n  - Dome\n  - Tunnel\n```\n';

// An invented line in `claude`'s shape (backend/tests/fixtures/raw/), naming its conversation.
const REPLY = JSON.stringify({
  type: 'assistant',
  message: { id: 'msg_gas', content: [{ type: 'text', text: 'The gas one.' }] },
  parent_tool_use_id: null,
  session_id: '7b2e9c41-3f8d-4a65-b1c0-5d9e2a7f8c36',
});

const isVersion = (of: Request | Response) => new URL(of.url()).pathname === VERSION;

/** As in a roll of the app's: the page's stream breaks, and stands again. */
async function roll(outage: Outage, hearing: Hearing): Promise<void> {
  await outage.drop();
  await hearing.lost();
  await outage.end();
}

/** The shell holds the reload of the app's page back, for the reason given. */
const held = (page: Page, hold: 'words' | 'saving' | 'focus') =>
  waitTestEvent<UiStateTestEvent>(
    topPage(page),
    'ui_state',
    ({ scope, metadata }) => scope === 'shell.reload' && metadata?.of === 'projects' && metadata.held === hold,
  );

/** Marks what the page draws in `root`, which a page that is loaded again doesn't have. */
const mark = (root: Locator) => root.evaluate((element) => void (element.dataset.marked = ''));

/** How often the browser's tab was loaded, and the app's frame in it, from here on. */
function loads(page: Page): { tab: number; app: number } {
  const counted = { tab: 0, app: 0 };
  page.on('request', (request) => {
    if (!request.isNavigationRequest()) return;
    if (request.frame().parentFrame() === null) counted.tab += 1;
    else counted.app += 1;
  });
  return counted;
}

test('the app’s frame is loaded again alone, at its address, once, whatever later than the stream its server answers', { tag: ['@core', '@live'] }, async ({
  page,
  people,
  projects,
  timeline,
  around,
  outage,
  hearing,
  pageServer,
}) => {
  const me = await people.signIn();
  const id = await projects.make({ name: makeUnique('Rolled'), members: [me.handle!] });
  await timeline.open(id);
  await hearing.live();
  await mark(timeline.root);
  const loaded = loads(page);

  await pageServer.release();
  await expectConsoleError(page, /ERR_BLOCKED_BY_CLIENT/);
  const answers = await noServer(page, VERSION);
  const asked = page.waitForEvent('requestfailed', isVersion);
  await roll(outage, hearing);
  await asked;
  await hearing.live();
  await expect(timeline.root).toHaveAttribute('data-marked');

  await answers();
  await expect(timeline.root).not.toHaveAttribute('data-marked');
  await expect(page).toHaveURL(projectAddress(id));
  await hearing.live();
  expect(loaded).toEqual({ tab: 0, app: 1 });

  // The page that came is the newer one, which it finds each time its stream is back.
  await pageServer.clearUp();
  await mark(timeline.root);
  const looked = page.waitForResponse(isVersion);
  await roll(outage, hearing);
  await (await looked).finished();
  await hearing.settled();
  await around.chatEntry.click();
  await around.projectsEntry.click();
  await expect(timeline.root).toHaveAttribute('data-marked');
  expect(loaded).toEqual({ tab: 0, app: 1 });
});

test('it waits while a console holds words, then while their answer is on its way, and comes once that is saved', { tag: '@wire' }, async ({
  page,
  people,
  projects,
  timeline,
  outage,
  hearing,
  pageServer,
}) => {
  const me = await people.signIn();
  const id = await projects.makeWithSession({ name: makeUnique('Half written'), members: [me.handle!] });
  const decision = await projects.place(id, { kind: 'decision', title: 'Which tent?', text: DECISION });
  await timeline.open(id);
  await hearing.live();
  const { block } = timeline.item(decision);
  await mark(timeline.root);
  await block.other.click();
  await block.field.fill('Neither: the van');

  await pageServer.release();
  await roll(outage, hearing);
  await held(page, 'words');

  // The console closes on the block's Send, before the page has its answer's, which is held until the shell has said that
  // the reload waits for it.
  const land = await holdAnswers(page, '/api/projects/ui/items/*/blocks/*/answer');
  await block.answerSend.click();
  await expect(block.console).toHaveCount(0);
  await held(page, 'saving');
  await expect(timeline.root).toHaveAttribute('data-marked');
  await land();
  await expect(timeline.root).toBeVisible();
  await expect(timeline.root).not.toHaveAttribute('data-marked');
  expect((await projects.block(id, decision)).answer).toBe('Neither: the van');
});

test('it waits for a write that no press made, as the mark that a reply was seen', { tag: '@wire' }, async ({
  page,
  people,
  projects,
  controller,
  timeline,
  chat,
  chats,
  outage,
  hearing,
  pageServer,
}) => {
  const me = await people.signIn();
  const id = await projects.make({ name: makeUnique('Seen'), members: [me.handle!] });
  const read = chat.read();
  await timeline.open(id);
  await read;
  const { chat: begun, session } = await chats.start(id, 'Which stove?');
  await chat.live(begun);
  await mark(timeline.root);

  const land = await holdAnswers(page, '/api/projects/ui/projects/*/chat/read');
  const marking = page.waitForRequest(isRequestTo(`/api/projects/ui/projects/${id}/chat/read`));
  await controller.play(chats.store, session, [REPLY]);
  await controller.finish(chats.store, session, 'success', 'The gas one.');
  await marking;
  await pageServer.release();
  await roll(outage, hearing);
  await held(page, 'saving');
  await expect(timeline.root).toHaveAttribute('data-marked');
  await land();
  await expect(timeline.root).toBeVisible();
  await expect(timeline.root).not.toHaveAttribute('data-marked');
});

test('it waits while the chat’s field has the focus, whose words are there after it', { tag: '@persist' }, async ({
  page,
  people,
  projects,
  timeline,
  chat,
  outage,
  hearing,
  pageServer,
}) => {
  const me = await people.signIn();
  const id = await projects.make({ name: makeUnique('Kept'), members: [me.handle!] });
  await timeline.open(id);
  await hearing.live();
  await mark(timeline.root);
  await chat.field.fill('Which stove?');

  await pageServer.release();
  await roll(outage, hearing);
  await held(page, 'focus');
  await expect(timeline.root).toHaveAttribute('data-marked');
  await chat.field.blur();
  await expect(timeline.root).toBeVisible();
  await expect(timeline.root).not.toHaveAttribute('data-marked');
  await chat.expectWords('Which stove?');
});
