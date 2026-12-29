/**
 * The side panel's Chat tab (F130.1, F113): with no chat open the latest closed one shows above
 * "Chat closed · <time>", and the next message starts a new chat below it; "Load previous" at the
 * top loads the chat before. How far back it shows is kept in the page, by the project, back from
 * another tab, and a reload starts from the latest (C9); a chat opened since it last showed has it
 * show the latest alone, and none of those it left while the list the project's change outdated is
 * read again (C11). "The chat did not load." stands where that read fails (F113). Where the view
 * stays as the chat before loads, and what shows while the list is read, are
 * src/components/chat/project-chat-reach.browser.test.tsx's, a chat with nothing in it
 * project-chat-read.browser.test.tsx's, and a phone's column chat-section.browser.test.tsx's.
 */

import type { Page } from '@playwright/test';
import type { components } from '@/lib/api/generated/types';
import { apiParts } from '../../support/api-routes';
import { test, expect } from '../../support/fixtures';
import { expectConsoleError, makeUnique } from '../../support/helpers';
import type { Chats } from '../../support/chats';
import type { Controller } from '../../support/controller';
import { projectAddress, type Projects } from '../../support/projects';
import { ZONE, clock, text } from './support';

test.use({ timezoneId: ZONE });

type ProjectList = components['schemas']['ProjectListResponseSchema.e86ccd6'];

/** A project's two chats, each answered: the first closed by a Finish, and after a Reopen the second, open. */
async function closedThenOpen(
  { projects, controller, chats }: { projects: Projects; controller: Controller; chats: Chats },
  project: string,
): Promise<void> {
  const first = await chats.start(project, 'Plan the route.');
  await controller.play(chats.store, first.session, [text('route', 'By the lake.')]);
  await controller.finish(chats.store, first.session, 'success', 'By the lake.');
  await chats.idle(project);
  await projects.transition(project, 'finished');
  await projects.transition(project, 'reopened');
  const second = await chats.start(project, 'And the tent?');
  await controller.play(chats.store, second.session, [text('tent', 'The dome.')]);
  await controller.finish(chats.store, second.session, 'success', 'The dome.');
  await chats.idle(project);
}

/** The chats the page sets out to draw from the call on, each by a request for its stream or its records; read by the answer. */
function chatsDrawn(page: Page): () => string[] {
  const drawn = new Set<string>();
  const drawings = ['/api/projects/ui/sessions/*/stream', '/api/projects/ui/sessions/*/records'].map(apiParts);
  page.on('request', (request) => {
    for (const chatOf of drawings) chatOf(new URL(request.url()).pathname)?.forEach((chat) => drawn.add(chat));
  });
  return () => [...drawn];
}

test.describe('The Chat tab’s closed chats', () => {
  test('shows a closed chat above “Chat closed · <time>” and the next message’s chat below it; opened again, the latest alone, “Load previous” loading the chat before', { tag: ['@core', '@live'] }, async ({
    people,
    projects,
    controller,
    timeline,
    chat,
    chats,
  }) => {
    const me = await people.signIn();
    const project = await projects.make({ name: makeUnique('Closed'), members: [me.handle!] });
    await timeline.open(project);
    const first = await chats.start(project, 'Plan the route.');
    await controller.play(chats.store, first.session, [text('route', 'By the lake.')]);
    await controller.finish(chats.store, first.session, 'success', 'By the lake.');
    await expect(chat.replyEnds).toHaveCount(1);

    // Finish closes the chat; after Reopen the next message starts another, below the line.
    await projects.transition(project, 'finished');
    const [closed] = (await chats.list(project)).chats;
    expect(closed!.closed_at).not.toBeNull();
    // The line has the time of the close's record, which can be of the minute before `closed_at`.
    await expect(chat.closed).toHaveCount(1);
    const { records } = await projects.records(closed!.id);
    await expect(chat.closed).toHaveText(`Chat closed · ${clock(records.at(-1)!.at)}`);
    await projects.transition(project, 'reopened');
    const second = await chats.start(project, 'And the tent?');
    await controller.play(chats.store, second.session, [text('tent', 'The dome.')]);
    await controller.finish(chats.store, second.session, 'success', 'The dome.');
    await expect(chat.messageTexts).toHaveText(['Plan the route.', 'And the tent?']);
    await expect(chat.texts).toHaveText(['By the lake.', 'The dome.']);
    await expect(chat.closed).toHaveCount(1);
    await expect(chat.before).toHaveCount(0);

    // Opened again: the latest chat alone, the one before behind *load more*.
    await timeline.open(project);
    await expect(chat.texts).toHaveText(['The dome.']);
    await expect(chat.messageTexts).toHaveText(['And the tent?']);
    await expect(chat.closed).toHaveCount(0);
    await expect(chat.before).toHaveText('Load previous');
    await chat.before.click();
    await expect(chat.messageTexts).toHaveText(['Plan the route.', 'And the tent?']);
    await expect(chat.texts).toHaveText(['By the lake.', 'The dome.']);
    await expect(chat.closed).toHaveCount(1);
    await expect(chat.before).toHaveCount(0);
  });

  test('opened again after a chat opened while it did not show shows that chat alone: from another project, on the list as the page last read it, and from the Documents tab, on the list read meanwhile', { tag: '@cache' }, async ({
    page,
    people,
    projects,
    controller,
    timeline,
    projectList,
    projectHead,
    panel,
    chat,
    chats,
  }) => {
    const me = await people.signIn();
    const name = makeUnique('Away');
    const project = await projects.make({ name, members: [me.handle!] });
    const other = makeUnique('Elsewhere');
    const otherId = await projects.make({ name: other, members: [me.handle!] });
    await closedThenOpen({ projects, controller, chats }, project);
    await timeline.open(project);
    await chat.before.click();
    await expect(chat.messageTexts).toHaveText(['Plan the route.', 'And the tent?']);
    // Back from the Documents tab with no chat opened meanwhile, it shows both still.
    await panel.documentsTab.click();
    await expect(chat.root).toHaveCount(0);
    await chat.tab.click();
    await expect(chat.messageTexts).toHaveText(['Plan the route.', 'And the tent?']);
    await expect(chat.before).toHaveCount(0);

    // Away on another project, its list no longer read, the chat closes and another opens. The
    // project lists' read that has it finished is the page's word that it heard of the project's
    // change, after which the list it holds is read again once it shows.
    await projectList.tab(other).click();
    await expect(page).toHaveURL(projectAddress(otherId));
    await expect(projectHead.name).toHaveText(other);
    const heard = page.waitForResponse(
      async (response) =>
        new URL(response.url()).pathname === '/api/projects/ui/projects' &&
        response.request().method() === 'GET' &&
        ((await response.json()) as ProjectList).projects.some((each) => each.id === project && each.finished_at !== null),
    );
    await projects.transition(project, 'finished');
    await heard;
    await projects.transition(project, 'reopened');
    const third = await chats.start(project, 'And the stove?');
    await controller.play(chats.store, third.session, [text('stove', 'The gas one.')]);
    await controller.finish(chats.store, third.session, 'success', 'The gas one.');

    // Back, on the list as the page last read it: what it shows waits for the read its opening makes,
    // none of the chats left drawn meanwhile.
    const drawn = chatsDrawn(page);
    await projectList.tab(name).click();
    await expect(page).toHaveURL(projectAddress(project));
    await expect(chat.replyEnds).toHaveCount(1);
    await expect(chat.messageTexts).toHaveText(['And the stove?']);
    await expect(chat.closed).toHaveCount(0);
    await expect(chat.before).toHaveText('Load previous');
    expect(drawn()).toEqual([third.chat]);

    // Away on the Documents tab, the list read as it changes, another chat opens; its reply's dot
    // says the page read it.
    await chat.before.click();
    await expect(chat.messageTexts).toHaveText(['And the tent?', 'And the stove?']);
    await panel.documentsTab.click();
    await projects.transition(project, 'finished');
    await projects.transition(project, 'reopened');
    const fourth = await chats.start(project, 'And the pegs?');
    await controller.play(chats.store, fourth.session, [text('pegs', 'Twelve.')]);
    await controller.finish(chats.store, fourth.session, 'success', 'Twelve.');
    await expect(chat.tabDot).toBeVisible();
    await chat.tab.click();
    await expect(chat.replyEnds).toHaveCount(1);
    await expect(chat.messageTexts).toHaveText(['And the pegs?']);
    await expect(chat.before).toHaveText('Load previous');
  });
});

test.describe('The Chat tab’s read', () => {
  test('says “The chat did not load.” where it fails, and draws the chat once a later read lands', { tag: '@wire' }, async ({
    page,
    people,
    projects,
    timeline,
    panel,
    controller,
    chat,
    chats,
  }) => {
    const subject = makeUnique('subject');
    const me = await people.signIn({ subject });
    const project = await projects.make({ name: makeUnique('Failed'), members: [me.handle!] });
    const { session } = await chats.start(project, 'Is the tent packed?');
    await controller.play(chats.store, session, [text('packed', 'It is packed.')]);
    await controller.finish(chats.store, session, 'success', 'It is packed.');
    // Seen to its end: the tab marks nothing while the list's reads fail.
    await chats.seen(project);
    // Left on the Documents tab, and the page opened afresh: the project and its chats, which the
    // Chat tab reads for its dot, are read before the tab opens.
    await timeline.open(project);
    await panel.documentsTab.click();
    await timeline.open(project);
    await expect(chat.root).toHaveCount(0);

    // The browser's session now lacks the editor role, and the API refuses the list's next read.
    await expectConsoleError(page, /403/);
    await people.withoutRole({ subject });
    await timeline.refocus();
    await chat.tab.click();
    await expect(chat.failed).toHaveText('The chat did not load.');
    await expect(chat.messages).toHaveCount(0);
    await expect(chat.empty).toHaveCount(0);

    // The same person with the role again, whose browser's connection the chat's stream takes.
    await people.firstSignIn({ subject });
    await timeline.refocus();
    await expect(chat.failed).toHaveCount(0);
    await expect(chat.messageTexts).toHaveText(['Is the tent packed?']);
    await expect(chat.texts).toHaveText(['It is packed.']);
  });
});
