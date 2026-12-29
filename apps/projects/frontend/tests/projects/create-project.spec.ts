/**
 * Create project at the end of a draft's definition chat (F48; D119), never in the head: none while
 * Pilot writes, and live once his turn ends, an ask the draft leaves open holding nothing back; none
 * while the chat is read. Its question's act pressed, the timeline opens at once with the opening
 * first, the person's words, the draft's copy and the material the definition chat attached on it
 * (F48.2, F18.1, F18.2), the head the open project's and the panel's tabs Chat and Documents, the
 * project document first under Documents (F37.4). The Chat tab shows the definition chat above its
 * line, with no label (F130.1), and the next message opens a new chat below it (F48.2). The setup,
 * Pilot's first background job, failed, offers Retry: a fresh setup at the project's next place, the
 * failed one its line from then on, its session log saying how it failed and opening the retry's log
 * (D2, F26.4).
 * Create pauses the new project, its setup let through: it is pausing while the setup runs, a work item
 * placed meanwhile held, "Paused", and paused once the setup's turn ends, the ready box, with Resume,
 * the timeline's last row, gone for good at its Resume, which lets the held work item go on; a person's
 * pause shows none (F48.3). The button's box and its question are src/components/projects/
 * create-project.browser.test.tsx's, the setup's tile, its Retry's question and its line
 * src/components/timeline/work-setup.browser.test.tsx's and work-retry.browser.test.tsx's, the ready
 * box's look project-ready.browser.test.tsx's there, and when a job offers Retry
 * src/hooks/use-work-acts.test.ts's.
 */

import type { Page, Request } from '@playwright/test';
import { isRequestTo } from '../support/api-routes';
import { test, expect } from '../support/fixtures';
import type { Chats } from '../support/chats';
import type { Controller } from '../support/controller';
import { makeUnique, makeUniqueToken, waitTestEvent } from '../support/helpers';
import { holdAnswers } from '../support/network';
import type { ChatPage } from '../support/page-objects/chat-page';
import type { ProjectHeadPage } from '../support/page-objects/project-head-page';
import type { Projects } from '../support/projects';
import type { FormTestEvent } from '@/lib/test/test-events';

// Invented lines in `claude`'s shapes (backend/tests/fixtures/raw/), each naming its conversation.
const CONVERSATION = '5c8e2a17-9b4d-4e63-a1f0-7d2b6c9e3f58';
const text = (id: string, words: string) =>
  JSON.stringify({
    type: 'assistant',
    message: { id: `msg_${id}`, content: [{ type: 'text', text: words }] },
    parent_tool_use_id: null,
    session_id: CONVERSATION,
  });

const WORDS = 'Let us plan the summer trip by the lake.';
const REPLY = 'I drafted the trip; where you sleep is still open.';
const SETUP = 'Setting up the project';

const SLEEP = '## Where do we sleep?\n\n```decision id=D1\noptions:\n  - Tent\n  - Cabin\n```\n';
const draftText = (title: string, slug: string) => [`---\nslug: ${slug}\n---\n`, `# ${title}\n`, 'A week by the lake.\n', SLEEP].join('\n');

interface Drafting {
  page: Page;
  projects: Projects;
  projectHead: ProjectHeadPage;
  controller: Controller;
  chats: Chats;
  definitionChat: ChatPage;
}

/**
 * A draft of the signed-in person's, open on its page: its definition chat's first message and
 * Pilot's reply, the draft saved with its title, its open ask and its slug, a file attached hung
 * on nothing, and the store ready for the project's folder. Answers its id, title, slug, folder, the
 * attached file's id and its definition chat's session in the store.
 */
async function drafted({ page, projects, projectHead, controller, chats, definitionChat }: Drafting, handle: string) {
  const { id, folder } = await projects.makeDraft({ members: [handle] });
  await projectHead.open(id);
  const opened = await chats.opening(id, folder);
  await definitionChat.field.fill(WORDS);
  await definitionChat.send.click();
  const session = await opened();
  const title = makeUnique('Summer trip');
  const slug = `summer-${makeUniqueToken().toLowerCase()}`;
  await projects.saveProjectDocument(id, 'draft', draftText(title, slug));
  const {
    ids: [packing],
  } = await projects.attachToDraft(id, [{ title: 'Packing list', filename: 'packing.txt', content_type: 'text/plain', content: 'Tent, stove, lamp.\n' }]);
  // None while Pilot writes, and it comes live as his turn ends, the draft's ask open.
  await expect(projectHead.name).toHaveText(title);
  await expect(page.getByTestId('project.create')).toHaveCount(0);
  await controller.play(chats.store, session, [text('one', REPLY)]);
  await controller.finish(chats.store, session, 'success', REPLY);
  await expect(definitionChat.createButton).toBeVisible();
  return { id, title, slug, folder, packing, session };
}

test.describe('Create project', () => {
  test('stands nowhere while the definition chat’s read is on its way, and shows once it lands', { tag: '@live' }, async ({
    page,
    people,
    projects,
    projectHead,
    projectList,
    timeline,
    controller,
    chats,
    definitionChat,
    shell,
  }) => {
    const me = await people.signIn();
    const { id, title } = await drafted({ page, projects, projectHead, controller, chats, definitionChat }, me.handle!);
    const elsewhere = makeUnique('Elsewhere');
    const other = await projects.make({ name: elsewhere, members: [me.handle!] });
    await timeline.open(other);

    // The switch keeps the screen it leaves until the draft's chats are read (H5): they alone are held on their way.
    const land = await holdAnswers(page, `/api/projects/ui/projects/${id}/chats`);
    const asked = page.waitForRequest(`**/api/projects/ui/projects/${id}/chats`);
    await projectList.tab(title).click();
    await asked;
    await expect(shell.loading).toBeVisible();
    await expect(projectHead.name).toHaveText(elsewhere);
    await expect(definitionChat.createReady).toHaveCount(0);

    const read = definitionChat.read();
    await land();
    await read;
    await expect(projectHead.name).toHaveText(title);
    await expect(definitionChat.texts).toHaveText([REPLY]);
    await expect(definitionChat.createReady).toBeVisible();
  });

  test('opens the timeline at once with the opening first: the person’s words, the draft’s copy and the material attached on it; the head is the open project’s, the panel’s tabs Chat and Documents, the project document first', { tag: '@flow' }, async ({
    page,
    people,
    projects,
    projectHead,
    controller,
    chats,
    definitionChat,
    timeline,
    panel,
  }) => {
    const me = await people.signIn();
    const { id, title, slug } = await drafted({ page, projects, projectHead, controller, chats, definitionChat }, me.handle!);
    await expect(panel.tabs).toHaveText(['Draft', /^Documents/]);
    await chats.ready(id, slug);

    await definitionChat.create();

    await expect(timeline.opening).toBeVisible();
    await expect(definitionChat.root).toHaveCount(0);
    await expect(timeline.openingWho).toContainText('You started this project');
    await expect(timeline.openingWords).toHaveText(WORDS);
    await expect(timeline.openingAttachments).toHaveText([title, 'Packing list']);
    const setup = (await projects.timeline(id)).items.find((item) => item.work?.pilots_own)!;
    expect(setup.title).toBe(SETUP);
    const [opening, first] = await Promise.all([timeline.opening.boundingBox(), timeline.item(setup.id).root.boundingBox()]);
    expect(opening!.y + opening!.height).toBeLessThanOrEqual(first!.y);

    expect((await projects.head(id)).state).toBe('open');
    await expect(projectHead.name).toHaveText(title);
    await expect(projectHead.draft).toHaveCount(0);
    await expect(projectHead.autopilot).toBeVisible();
    await expect(projectHead.step).toBeVisible();

    // The draft's Draft tab, remembered, reads as Chat.
    await expect(panel.tabs).toHaveText(['Chat', /^Documents/]);
    await expect(panel.root).toHaveAttribute('aria-label', 'The project’s chat and documents');
    await panel.documentsTab.click();
    await expect(panel.headings).toHaveText(['Attachments', 'In the timeline']);
    await expect(panel.projectDocument.root).toBeVisible();
    await expect(panel.projectDocument.title).toHaveText(title);
    await expect(panel.handbook.root).toBeVisible();
    await expect(panel.journal.root).toBeVisible();
    await panel.projectDocument.root.click();
    await expect(page).toHaveURL(`/projects/${slug}/project`);
  });

  test('moves the page to the project’s slug, the project remembered as before, its tab line and its words not sent kept, a tab opened while drafting showing at the slug with no lookup; its draft’s name still opens it there, the rest of the address kept', { tag: '@flow' }, async ({
    page,
    people,
    projects,
    projectHead,
    controller,
    chats,
    definitionChat,
    overlay,
    panel,
    docTabs,
    chat,
  }) => {
    const me = await people.signIn();
    const { id, title, slug, folder, packing } = await drafted({ page, projects, projectHead, controller, chats, definitionChat }, me.handle!);
    await chats.ready(id, slug);
    await panel.documentsTab.click();
    await panel.attachment(packing).root.click();
    await expect(page).toHaveURL(await projects.linkAt(`/projects/${folder}/attachments/${packing}`));
    await docTabs.first.click();
    await expect(page).toHaveURL(`/projects/${folder}`);
    await definitionChat.field.fill('Which stove?');
    const remembered = () => page.evaluate(() => (JSON.parse(localStorage.getItem('pilot')!) as { project: string }).project);
    // A mark on the head's element, which a screen drawn afresh would not carry.
    await projectHead.root.evaluate((head) => void ((head as HTMLElement).dataset.kept = 'yes'));

    await definitionChat.create();

    await expect(page).toHaveURL(`/projects/${slug}`);
    await expect(projectHead.name).toHaveText(title);
    await expect(projectHead.root).toHaveAttribute('data-kept', 'yes');
    expect(await remembered()).toBe(id);
    await expect(docTabs.attachment(packing).root).toBeVisible();
    expect(await docTabs.keys()).toEqual([`attachment ${packing}`]);
    await chat.tab.click();
    await chat.expectWords('Which stove?');
    await page.reload();
    await expect(docTabs.attachment(packing).root).toBeVisible();
    expect(await docTabs.keys()).toEqual([`attachment ${packing}`]);
    await chat.expectWords('Which stove?');
    // The tab, opened at the draft's name and not showing at Create, is at the slug: no lookup.
    const lookups: string[] = [];
    const isLookup = isRequestTo('/api/projects/ui/projects/lookup');
    const looked = (request: Request) => void (isLookup(request) && lookups.push(request.url()));
    page.on('request', looked);
    await docTabs.attachment(packing).show.click();
    await expect(page).toHaveURL(await projects.linkAt(`/projects/${slug}/attachments/${packing}`));
    await expect(overlay.title).toHaveText('Packing list');
    await expect(docTabs.attachment(packing).show).toHaveAttribute('aria-selected', 'true');
    page.off('request', looked);
    expect(lookups).toEqual([]);
    await page.goto(`/projects/${folder}/project-document`);
    await expect(page).toHaveURL(`/projects/${slug}/project`);
    await expect(overlay.title).toHaveText(title);
    expect(await remembered()).toBe(id);
  });

  test('leaves the definition chat in the Chat tab above its line, with no label, and the next message opens a new chat below it', { tag: '@flow' }, async ({
    page,
    people,
    projects,
    projectHead,
    controller,
    chats,
    definitionChat,
    chat,
  }) => {
    const me = await people.signIn();
    const { id, slug, session } = await drafted({ page, projects, projectHead, controller, chats, definitionChat }, me.handle!);
    // The same person writes from another device: Pilot is writing, and the button is gone until his turn ends.
    await chats.send(id, 'And a canoe?');
    await chats.working(session);
    await expect(definitionChat.createReady).toHaveCount(0);
    await controller.play(chats.store, session, [text('canoe', 'A canoe it is.')]);
    await controller.finish(chats.store, session, 'success', 'A canoe it is.');
    await expect(definitionChat.createButton).toBeVisible();
    const setup = await chats.opening(id, slug);
    await definitionChat.create();
    await setup();

    await expect(chat.tab).toHaveAttribute('aria-selected', 'true');
    await expect(chat.messageTexts).toHaveText([WORDS, 'And a canoe?']);
    await expect(chat.texts).toHaveText([REPLY, 'A canoe it is.']);
    await expect(chat.closed).toHaveCount(1);
    await expect(chat.closed).toHaveAttribute('data-cause', 'created');
    await expect(chat.closed).toHaveText('');

    const opened = await chats.opening(id, slug);
    await chat.field.fill('What comes first?');
    await chat.send.click();
    await opened();
    expect((await chats.list(id)).chats.map((each) => [each.kind, each.close_cause])).toEqual([
      ['definition', 'created'],
      ['project', null],
    ]);
    await expect(chat.messageTexts).toHaveText([WORDS, 'And a canoe?', 'What comes first?']);
    const [line, message] = await Promise.all([chat.closed.boundingBox(), chat.messages.last().boundingBox()]);
    expect(line!.y).toBeLessThan(message!.y);
  });
});

test.describe('Create project on a phone', () => {
  test.use({ viewport: { width: 390, height: 844 }, hasTouch: true });

  test('stands at the chat’s end, and none in the head; pressed, the timeline opens', { tag: ['@core', '@wire'] }, async ({
    page,
    people,
    projects,
    projectHead,
    controller,
    chats,
    definitionChat,
    timeline,
  }) => {
    const me = await people.signIn();
    const { id, slug } = await drafted({ page, projects, projectHead, controller, chats, definitionChat }, me.handle!);
    await expect(projectHead.root.getByTestId('project.create')).toHaveCount(0);
    await expect(definitionChat.lines.last()).toHaveAttribute('data-testid', 'project.create-ready');

    await chats.ready(id, slug);
    await definitionChat.create();
    await expect(timeline.opening).toBeVisible();
    await expect(definitionChat.root).toHaveCount(0);
    expect((await projects.head(id)).state).toBe('open');
  });
});

test.describe('The setup', () => {
  test('failed, it offers Retry; pressed, a fresh setup at the next place takes it on, the failed one its line, its log saying it was retried and opening the retry’s', { tag: '@wire' }, async ({
    page,
    people,
    projects,
    projectHead,
    controller,
    chats,
    definitionChat,
    timeline,
    sessionLog,
  }) => {
    const me = await people.signIn();
    const { id, slug } = await drafted({ page, projects, projectHead, controller, chats, definitionChat }, me.handle!);
    const started = await chats.opening(id, slug);
    await definitionChat.create();
    const session = await started();
    const setupId = (await projects.timeline(id)).items.find((item) => item.work?.pilots_own)!.id;
    const setup = timeline.item(setupId);
    await expect(setup.work.running).toBeVisible();
    await expect(setup.work.retry).toHaveCount(0);

    await controller.finish(chats.store, session, 'error', 'The model is overloaded.');
    await expect(setup.work.line).toHaveText('Failed · The model is overloaded.');
    const restarted = await chats.opening(id, slug);
    await setup.work.retry.click();
    await setup.work.retryAsk.yes.click();
    const again = await restarted();
    // Retried, the tile is its line, its title the link to its session log, with the focus Retry had.
    await expect(setup.root).toHaveAttribute('data-state', 'retried');
    await expect(setup.lineTitle).toBeFocused();

    const items = (await projects.timeline(id)).items;
    const retryId = items.find((item) => item.work?.pilots_own && item.id !== setupId)!.id;
    expect(items.at(-1)!.id).toBe(retryId);
    expect((await projects.work(id, setupId)).retried!.id).toBe(retryId);
    const retry = timeline.item(retryId);
    await expect(retry.title).toHaveText(SETUP);
    await expect(retry.work.running).toBeVisible();

    // Its session log has the brief the server sent it as Pilot's message, how it failed, and under
    // that that it was retried, the words the link to the retry's log, which takes its place.
    await setup.lineTitle.click();
    await expect(sessionLog.title).toHaveAttribute('title', `Session ${setupId}`);
    await expect(sessionLog.sentTexts).toContainText('The plan: plan.json, empty.');
    await expect(sessionLog.tail).toHaveAttribute('data-mark', 'failed');
    await sessionLog.retriedLink.click();
    await expect(sessionLog.title).toHaveAttribute('title', `Session ${retryId}`);
    await expect(sessionLog.retried).toHaveCount(0);
    await page.keyboard.press('Escape');
    await expect(sessionLog.overlay).toHaveCount(0);

    await controller.finish(chats.store, again, 'success', 'The plan is written.');
    await expect(retry.root).toHaveAttribute('data-state', 'done');
    await expect(setup.root).toHaveAttribute('data-state', 'retried');
  });
});

test.describe('The pause at Create', () => {
  test('pausing while the setup runs, a work item placed meanwhile held; paused once its turn ends, the ready box at the timeline’s foot, gone at its Resume, which lets the work item go on; a person’s pause shows none', { tag: '@wire' }, async ({
    page,
    people,
    projects,
    projectHead,
    projectList,
    controller,
    chats,
    definitionChat,
    timeline,
  }) => {
    const me = await people.signIn();
    const { id, title, slug } = await drafted({ page, projects, projectHead, controller, chats, definitionChat }, me.handle!);
    const started = await chats.opening(id, slug);
    await definitionChat.create();
    const session = await started();
    const setupId = (await projects.timeline(id)).items.find((item) => item.work?.pilots_own)!.id;
    const setup = timeline.item(setupId);
    await expect(setup.work.running).toBeVisible();
    const icon = projectList.statusIcon(title);
    await expect(icon.root).toHaveAttribute('data-status', 'pausing');

    const workId = await projects.startWork(id, { title: 'Pitching the tents', brief: 'Pitch the tents.', cwd: '/work/Example' });
    const work = timeline.item(workId);
    await expect(work.work.line).toHaveAttribute('data-state', 'held');
    await expect(work.work.cue).toHaveText('Paused');
    await expect(timeline.ready.root).toHaveCount(0);

    await controller.finish(chats.store, session, 'success', 'The plan is written.');
    await expect(setup.root).toHaveAttribute('data-state', 'done');
    await expect(icon.root).toHaveAttribute('data-status', 'paused');
    await expect(timeline.rows.last()).toHaveAttribute('data-testid', 'timeline.ready');
    await expect(timeline.ready.line).toHaveText('The project is set up and ready to start.');
    expect((await projects.list()).find((tab) => tab.id === id)!.badge.count).toBe(0);

    const resumed = waitTestEvent<FormTestEvent>(
      page,
      'form',
      (event) => event.formId === 'timeline.ready.resume' && event.phase === 'success' && event.fields?.project === id,
    );
    await timeline.ready.resume.click();
    await resumed;
    await expect(timeline.ready.root).toHaveCount(0);
    await expect(work.work.running).toBeVisible();
    await expect(icon.root).not.toHaveAttribute('data-status', 'paused');
    expect((await projects.timeline(id)).ready_after).toBeNull();

    // The first resume took the box away for good: a person's pause shows none.
    const paused = projectList.written(id, 'paused');
    await icon.root.click();
    await projectList.pauseAsk.yes.click();
    await paused;
    await expect(icon.root).toHaveAttribute('data-status', /^paus/);
    expect((await projects.timeline(id)).ready_after).toBeNull();
    await expect(timeline.ready.root).toHaveCount(0);
  });
});
