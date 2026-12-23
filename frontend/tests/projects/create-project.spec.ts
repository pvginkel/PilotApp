/**
 * Create project at the end of a draft's definition chat (F48; D119): none while nothing is drafted,
 * while Pilot writes or while the draft names no slug, never held back by an ask the draft leaves
 * open, and never in the head; once the project can be created, a box with a border, as wide as what
 * it holds and centred, scrolling with the chat, the button left of its muted line at the small size
 * off a phone and above it on one. Pressed, it asks first, in the app's one question (F67.1), its act
 * Create project in the primary with the job's mark under the mouse (F59.3), Cancel, Esc and a
 * press outside only dismissing it, and one standing as Pilot starts writing going with the button. Its act pressed, the timeline opens at once with the opening first, the person's words, the draft's copy
 * and the material the definition chat attached on it (F48.2, F18.1, F18.2), the head the open
 * project's and the panel's tabs Chat and Documents, the project document first under Documents
 * (F37.4). The Chat tab shows the definition chat above its line, with no label (F130.1), and
 * Discuss opens a new chat below it (F48.2). The setup, Pilot's first background job, is a work item
 * of Pilot's own: its line, its session log, no env chip and no Stop or Resume (F59.1, F26.3), and a
 * quiet done line once its turn ends. A job placed while it runs, the one after a worker's turn,
 * waits its turn behind it, on the worker's line, its session log saying so, and goes on once the
 * setup's turn ends (F59.1, F59.2).
 * Failed, it offers Retry where a worker's Resume is, asking first, its act Retry with the job's
 * mark: a fresh setup at the project's next place,
 * the failed one its line from then on, quiet as a done work item's, an orange triangle before its
 * title, the focus on that title, and its session log's tail saying how it failed and that it was
 * retried, the words opening the retry's log; a running or done job offers none (D2, F26.4). Dead at the quota wall, it offers none while its nudge is
 * owed, and once a reading brings the quota back the nudge carries it on (F135.3; D078). Create pauses the new project, its setup let through: it
 * is pausing while the setup runs, a work item placed meanwhile held, "Paused", and paused once the
 * setup's turn ends, the ready box, Create project's with Resume, at the timeline's foot, stuck there
 * over what scrolls under it and at the timeline's end once scrolled there, on the phone as off it,
 * gone for good at its Resume, which lets the held work item go on; a person's pause shows none
 * (F48.3).
 */

import type { Page } from '@playwright/test';
import { test, expect } from '../support/fixtures';
import type { Chats } from '../support/chats';
import { rawTurn, type Controller } from '../support/controller';
import { cssColour } from '../support/contrast';
import { expectConsoleError, makeUnique, makeUniqueToken, waitTestEvent } from '../support/helpers';
import { slowNetwork } from '../support/network';
import { heardClicks } from '../support/steps';
import type { ChatPage } from '../support/page-objects/chat-page';
import type { TimelinePage } from '../support/page-objects/timeline-page';
import type { ProjectHeadPage } from '../support/page-objects/project-head-page';
import type { Projects } from '../support/projects';
import { PHONE_ZOOM } from '../support/screen';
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
const HOW = 'Hand the project to Pilot: it sets it up and starts the plan';
const SETUP = 'Setting up the project';
const READY = 'The project is ready to be created.';
/** Claude's words at the week's wall, as the invented turn at the wall (`turn_wall`) ends. */
const LIMIT = 'Weekly limit reached ∙ resets Jan 4, 12am';
/** The title of the job after a worker's turn that registered nothing (backend/app/services/job_service.py). */
const NEXT = 'Deciding what is next';

const SLEEP = '## Where do we sleep?\n\n```decision id=D1\noptions:\n  - Tent\n  - Cabin\n```\n';
const draftText = (title: string, slug?: string) =>
  [...(slug === undefined ? [] : [`---\nslug: ${slug}\n---\n`]), `# ${title}\n`, 'A week by the lake.\n', SLEEP].join('\n');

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
async function drafted({ projects, projectHead, controller, chats, definitionChat }: Drafting, handle: string) {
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
  await controller.play(chats.store, session, [text('one', REPLY)]);
  await controller.finish(chats.store, session, 'success', REPLY);
  await expect(definitionChat.createButton).toBeVisible();
  return { id, title, slug, folder, packing, session };
}

/** Create project's box and what it holds, where they stand on the page. */
async function boxes(definitionChat: ChatPage) {
  const [box, button, line, column] = await Promise.all(
    [definitionChat.createReady, definitionChat.createButton, definitionChat.createLine, definitionChat.root.getByTestId('chat')].map(
      async (each) => (await each.boundingBox())!,
    ),
  );
  return { box, button, line, column };
}

/** The warning's text colour, as the page computes it. */
async function warningText(page: Page): Promise<string> {
  return page.evaluate(() => {
    const probe = document.createElement('span');
    probe.style.color = 'hsl(var(--warning-text))';
    document.body.append(probe);
    const colour = getComputedStyle(probe).color;
    probe.remove();
    return colour;
  });
}

/** A time's clock in the browser's zone, as a line shows it. */
const clock = (page: Page, at: string) =>
  page.evaluate((time) => new Intl.DateTimeFormat('en-GB', { hour: '2-digit', minute: '2-digit' }).format(new Date(time)), at);

/**
 * Create project's box, the last thing in the transcript and so scrolling with it, with a border, as
 * wide as what it holds and centred in the chat's column, its line muted at the small size.
 */
async function expectReady(page: Page, definitionChat: ChatPage) {
  await expect(definitionChat.lines.last()).toHaveAttribute('data-testid', 'project.create-ready');
  await expect(definitionChat.body.getByTestId('project.create-ready')).toHaveCount(1);
  await expect(definitionChat.createReady).toHaveCSS('border-top-style', 'solid');
  // A pixel's border as the page draws one at its zoom.
  const { hairline, muted, small } = await page.evaluate(() => {
    const probe = document.createElement('span');
    probe.style.color = 'hsl(var(--muted-foreground))';
    probe.style.border = '1px solid';
    document.body.append(probe);
    const { borderTopWidth, color } = getComputedStyle(probe);
    probe.remove();
    return { hairline: borderTopWidth, muted: color, small: getComputedStyle(document.documentElement).getPropertyValue('--text-sm').trim() };
  });
  await expect(definitionChat.createReady).toHaveCSS('border-top-width', hairline);
  await expect(definitionChat.createLine).toHaveCSS('color', muted);
  await expect(definitionChat.createLine).toHaveCSS('font-size', small);
  const { box, button, line, column } = await boxes(definitionChat);
  expect(Math.abs(box.x + box.width / 2 - (column.x + column.width / 2))).toBeLessThan(1);
  // As wide as what it holds: its padding around the button and the line, and no more, at the page's zoom.
  const held = Math.max(button.x + button.width, line.x + line.width) - Math.min(button.x, line.x);
  const zoom = await page.evaluate(() => Number(getComputedStyle(document.documentElement).getPropertyValue('--zoom')));
  expect(box.width).toBeLessThan(held + 40 * zoom);
  expect(box.width).toBeLessThan(column.width);
}

test.describe('Create project', () => {
  test('shows at the definition chat’s end only once the project can be created: none while nothing is drafted, while Pilot writes or while the draft names no slug, never held back by the ask it leaves open, and none in the head', async ({
    page,
    people,
    projects,
    projectHead,
    controller,
    chats,
    definitionChat,
  }) => {
    const me = await people.signIn();
    const { id, folder } = await projects.makeDraft({ members: [me.handle!] });
    await projectHead.open(id);
    // No Create anywhere while a reason stands, the head's included: never a disabled one.
    const anywhere = page.getByTestId('project.create');
    await expect(definitionChat.empty).toBeVisible();
    expect((await projects.head(id)).create_refusal).toBe('nothing is drafted');
    await expect(anywhere).toHaveCount(0);

    const opened = await chats.opening(id, folder);
    await definitionChat.field.fill(WORDS);
    await definitionChat.send.click();
    const session = await opened();
    const title = makeUnique('Summer trip');
    await projects.saveProjectDocument(id, 'draft', draftText(title));
    await expect(projectHead.name).toHaveText(title);
    expect((await projects.head(id)).create_refusal).toBe('Pilot is writing');
    await expect(anywhere).toHaveCount(0);

    await controller.play(chats.store, session, [text('one', REPLY)]);
    await controller.finish(chats.store, session, 'success', REPLY);
    await expect(definitionChat.texts).toHaveText([REPLY]);
    await expect.poll(async () => (await projects.head(id)).create_refusal).toBe('the draft names no slug');
    await expect(anywhere).toHaveCount(0);

    // The draft's D1 stays open: no reason.
    await projects.saveProjectDocument(id, 'draft', draftText(title, `summer-${makeUniqueToken().toLowerCase()}`));
    await projects.endTurn(id);
    await expect(definitionChat.createButton).toBeVisible();
    expect((await projects.head(id)).create_refusal).toBeNull();
    await expect(definitionChat.createButton).toHaveText('Create project');
    await expect(definitionChat.createButton).toBeEnabled();
    await expect(definitionChat.createButton).toHaveAttribute('title', HOW);
    await expect(definitionChat.createLine).toHaveText(READY);
    await expect(anywhere).toHaveCount(1);
    await expect(projectHead.root.getByTestId('project.create')).toHaveCount(0);
  });

  test('asks first in the one question under it, its act Create project in the primary with the job’s mark, the button only asking; Cancel, Esc and a press outside only dismiss it, the focus back on the button, and nothing is created', async ({
    page,
    people,
    projects,
    projectHead,
    controller,
    chats,
    definitionChat,
  }) => {
    const me = await people.signIn();
    const { id } = await drafted({ page, projects, projectHead, controller, chats, definitionChat }, me.handle!);
    const button = definitionChat.createButton;
    const ask = definitionChat.createAsk;
    const address = page.url();
    // Send enabled under the question, so that a press through its layer would be heard.
    await definitionChat.field.fill('A line the question keeps from Send.');
    await expect(definitionChat.send).toBeEnabled();
    // The button only asks: under the mouse its plus stays.
    await button.hover();
    await expect(button.locator('.job-glyph')).toHaveCount(0);
    await expect(button.locator('.lucide-plus')).toBeVisible();

    await button.click();
    await expect(ask.root).toHaveText('Create projectCancel');
    await expect(ask.yes).toHaveClass(/\bbtn-primary\b/);
    await expect(ask.yes).toHaveAttribute('title', HOW);
    await expect(ask.cancel).toBeFocused();
    await expect(button).toHaveAttribute('aria-expanded', 'true');
    // Its act places the setup, Pilot's work: under the mouse its plus gives way to the job's mark (F59.3).
    await ask.yes.hover();
    await expect(ask.yes.locator('.job-glyph')).toBeVisible();
    await expect(ask.yes.locator('.lucide-plus')).toBeHidden();

    const clicks = await heardClicks(page);
    for (const dismiss of [
      () => ask.cancel.click(),
      () => page.keyboard.press('Escape'),
      // The composer's Send and the head's menu, under the layer.
      () => definitionChat.send.click({ force: true }),
      () => projectHead.menuButton.click({ force: true }),
    ]) {
      if ((await ask.root.count()) === 0) await button.click();
      await expect(ask.cancel).toBeFocused();
      const heard = await clicks();
      await dismiss();
      await expect(ask.root).toHaveCount(0);
      await expect(button).toBeFocused();
      expect(await clicks()).toBe(heard);
      expect(page.url()).toBe(address);
      await expect(projectHead.menu).toHaveCount(0);
    }
    expect((await projects.head(id)).state).toBe('draft');
    await expect(definitionChat.createReady).toBeVisible();
  });

  test('a question it leaves standing as Pilot starts writing goes with it: once the turn ends the button is back alone, and a press asks again', async ({
    page,
    people,
    projects,
    projectHead,
    controller,
    chats,
    definitionChat,
    deploymentSse,
  }) => {
    const me = await people.signIn();
    const { id, session } = await drafted({ page, projects, projectHead, controller, chats, definitionChat }, me.handle!);
    await deploymentSse.ensureConnected();
    const button = definitionChat.createButton;
    const ask = definitionChat.createAsk;
    await button.click();
    await expect(ask.root).toBeVisible();

    // The same person writes from another device: Pilot is writing, and the button is gone.
    await chats.send(id, 'And a canoe?');
    await chats.working(session);
    await expect(definitionChat.createReady).toHaveCount(0);
    await expect(ask.root).toHaveCount(0);

    await controller.play(chats.store, session, [text('canoe', 'A canoe it is.')]);
    await controller.finish(chats.store, session, 'success', 'A canoe it is.');
    await expect(button).toBeVisible();
    // Nobody pressed it again: no question.
    await expect(ask.root).toHaveCount(0);
    await expect(button).toHaveAttribute('aria-expanded', 'false');
    await button.click();
    await expect(ask.root).toBeVisible();
    await expect(ask.cancel).toBeFocused();
    expect((await projects.head(id)).state).toBe('draft');
  });

  test('stands at the chat’s end, scrolling with it: a box with a border, as wide as what it holds and centred, the button left of its muted line at the small size', async ({
    page,
    people,
    projects,
    projectHead,
    controller,
    chats,
    definitionChat,
  }) => {
    const me = await people.signIn();
    await drafted({ page, projects, projectHead, controller, chats, definitionChat }, me.handle!);
    await expectReady(page, definitionChat);
    const { button, line } = await boxes(definitionChat);
    expect(button.x + button.width).toBeLessThanOrEqual(line.x);
    expect(Math.abs(button.y + button.height / 2 - (line.y + line.height / 2))).toBeLessThan(2);
  });

  test('stands nowhere while the definition chat’s read is on its way, and shows once it lands', async ({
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
    const { title } = await drafted({ page, projects, projectHead, controller, chats, definitionChat }, me.handle!);
    const elsewhere = makeUnique('Elsewhere');
    const other = await projects.make({ name: elsewhere, members: [me.handle!] });
    await timeline.open(other);

    // The switch keeps the screen it leaves until the draft's chats are read (H5).
    const restore = await slowNetwork(page, 1_000);
    const read = definitionChat.read();
    await projectList.tab(title).click();
    await expect(shell.loading).toBeVisible();
    await expect(projectHead.name).toHaveText(elsewhere);
    await expect(definitionChat.createReady).toHaveCount(0);

    await read;
    await restore();
    await expect(projectHead.name).toHaveText(title);
    await expect(definitionChat.texts).toHaveText([REPLY]);
    await expect(definitionChat.createReady).toBeVisible();
  });

  test('stands nowhere while the definition chat did not load', async ({ page, people, projects, projectHead, timeline, controller, chats, definitionChat }) => {
    const subject = makeUnique('subject');
    const me = await people.signIn({ subject });
    await drafted({ page, projects, projectHead, controller, chats, definitionChat }, me.handle!);
    await expect(definitionChat.createReady).toBeVisible();
    // The reply shown at the chat's end is marked seen, and the mark's answer has the page read every
    // query again: after the swap, that round's read of the person is refused, and the app says
    // "No Access".
    await definitionChat.acted('read');

    // The browser's session now lacks the editor role, and the API refuses the list's next read.
    await expectConsoleError(page, /403/);
    await people.withoutRole({ subject });
    await timeline.refocus();
    await expect(definitionChat.failed).toHaveText('The chat did not load.');
    await expect(definitionChat.createReady).toHaveCount(0);
  });

  test('opens the timeline at once with the opening first: the person’s words, the draft’s copy and the material attached on it; the head is the open project’s, the panel’s tabs Chat and Documents, the project document first', async ({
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

  test('moves the page to the project’s slug, the project remembered as before, its tab line and its words not sent kept, a tab opened while drafting showing at the slug with no lookup; its draft’s name still opens it there, the rest of the address kept', async ({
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
    const looked = (request: { url(): string }) => void (request.url().includes('/api/projects/lookup') && lookups.push(request.url()));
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

  test('leaves the definition chat in the Chat tab above its line, with no label, and the next message opens a new chat below it', async ({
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
    const { id, slug } = await drafted({ page, projects, projectHead, controller, chats, definitionChat }, me.handle!);
    const setup = await chats.opening(id, slug);
    await definitionChat.create();
    await setup();

    await expect(chat.tab).toHaveAttribute('aria-selected', 'true');
    await expect(chat.messageTexts).toHaveText([WORDS]);
    await expect(chat.texts).toHaveText([REPLY]);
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
    await expect(chat.messageTexts).toHaveText([WORDS, 'What comes first?']);
    const [line, message] = await Promise.all([chat.closed.boundingBox(), chat.messages.last().boundingBox()]);
    expect(line!.y).toBeLessThan(message!.y);
  });
});

test.describe('Create project on a phone', () => {
  test.use({ viewport: { width: 390, height: 844 }, hasTouch: true });

  test('stands at the chat’s end in its box, centred, the button above its line, and none in the head; pressed, the timeline opens', { tag: '@core' }, async ({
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
    await expectReady(page, definitionChat);
    const { box, button, line } = await boxes(definitionChat);
    expect(button.y + button.height).toBeLessThanOrEqual(line.y);
    for (const each of [button, line]) expect(Math.abs(each.x + each.width / 2 - (box.x + box.width / 2))).toBeLessThan(1);

    await chats.ready(id, slug);
    await definitionChat.create();
    await expect(timeline.opening).toBeVisible();
    await expect(definitionChat.root).toHaveCount(0);
    expect((await projects.head(id)).state).toBe('open');
  });

  test('at 743 px wide, where the page is the phone’s, the button stands above its line', async ({
    page,
    people,
    projects,
    projectHead,
    controller,
    chats,
    definitionChat,
    phoneTabs,
  }) => {
    await page.setViewportSize({ width: 743, height: 844 });
    const me = await people.signIn();
    await drafted({ page, projects, projectHead, controller, chats, definitionChat }, me.handle!);
    await expect(phoneTabs.root).toBeVisible();
    const { button, line } = await boxes(definitionChat);
    expect(button.y + button.height).toBeLessThanOrEqual(line.y);
  });
});

test.describe('The setup', () => {
  test('is a work item of Pilot’s own: its line and its session log, no env chip and no Stop or Resume; its turn ended, a quiet done line', async ({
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
    // Its environment is the store's, once its start took it.
    await projects.environment(id, setupId);
    const setup = timeline.item(setupId);
    await expect(setup.title).toHaveText(SETUP);
    await expect(setup.work.running).toBeVisible();
    await expect(setup.work.line).toBeVisible();
    await expect(setup.head.getByTestId('timeline.work.session-log')).toHaveAccessibleName('Session log');
    await expect(setup.work.environment).toHaveCount(0);
    await expect(setup.work.stop).toHaveCount(0);
    await expect(setup.work.resume).toHaveCount(0);
    await expect(setup.work.row).toHaveCount(0);

    await setup.work.sessionLog.click();
    await expect(sessionLog.item).toHaveText(SETUP);
    await expect(sessionLog.title).toHaveAttribute('title', `Session ${setupId}`);
    await expect(sessionLog.environment).toHaveCount(0);
    // A job of Pilot's own shows its brief as Pilot's message, as a work item's log does.
    await expect(sessionLog.sentTexts).toHaveCount(1);
    await expect(sessionLog.sentTexts).toContainText('The plan: plan.json, empty.');
    await page.keyboard.press('Escape');
    await expect(sessionLog.overlay).toHaveCount(0);

    await controller.finish(chats.store, session, 'success', 'The plan is written.');
    await expect(setup.root).toHaveAttribute('data-state', 'done');
    await expect(setup.root).toHaveClass(/quiet/);
    await expect(setup.lineTitle).toHaveText(SETUP);
    await setup.line.hover();
    await setup.open.click();
    await expect(page).toHaveURL(`/projects/${slug}/sessions/${setupId}`);
  });

  test('a job placed while it runs, the one after a worker’s turn, waits its turn behind it, on the worker’s line, its session log saying so, and goes on once its turn ends', async ({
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
    // Create pauses the project; resumed, the worker's start is not held.
    await projects.transition(id, 'resumed');
    const work = await projects.startWork(id, { title: 'Surveying the camp', brief: 'Survey the camp.', cwd: '/work/Example' });
    await expect.poll(async () => (await projects.work(id, work)).state).toBe('running');
    const { id: environment } = await projects.environment(id, work);

    await controller.finish(environment, 'claude-1');

    let jobId: string | undefined;
    await expect
      .poll(async () => {
        jobId = (await projects.timeline(id)).items.find((item) => item.work?.pilots_own && item.title === NEXT)?.id;
        return jobId;
      })
      .toBeDefined();
    await expect(timeline.item(jobId!).root).toHaveCount(0);
    const job = timeline.item(work).job;
    await expect(job.root).toHaveText(NEXT);
    await expect(job.root).toHaveAttribute('data-state', 'held');
    await job.root.click();
    await expect(sessionLog.cue).toHaveText('Waiting for the job before it');
    await page.keyboard.press('Escape');
    await expect(sessionLog.overlay).toHaveCount(0);

    await controller.finish(chats.store, session, 'success', 'The plan is written.');
    await expect(job.root).toHaveAttribute('data-state', 'running');
  });

  test('failed, it offers Retry; pressed, a fresh setup at the next place takes it on, the failed one its quiet line under an orange triangle, its log’s tail saying it was retried and opening the retry’s', async ({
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
    await expect(setup.work.row).toHaveText('Retry');
    await expect(setup.work.resume).toHaveCount(0);
    await expect(setup.root).toHaveAttribute('data-state', 'open');
    // Failed, it can be acted on, which "N open above" counts; retried, no more.
    await expect(setup.root).toHaveAttribute('data-actionable', 'true');

    // It asks first, its act Retry in the primary; the act starts Pilot's work, so under the mouse
    // its icon gives way to the job's mark, Retry's own icon staying (F59.3).
    await setup.work.retry.hover();
    await expect(setup.work.retry.locator('.job-glyph')).toHaveCount(0);
    await setup.work.retry.click();
    await expect(setup.work.retryAsk.root).toHaveText('RetryCancel');
    await expect(setup.work.retryAsk.yes).toHaveClass(/\bbtn-primary\b/);
    await expect(setup.work.retryAsk.yes).toHaveAttribute('title', 'Retry the job: Pilot runs a fresh one for the same trigger');
    await expect(setup.work.retryAsk.cancel).toBeFocused();
    await setup.work.retryAsk.yes.hover();
    await expect(setup.work.retryAsk.yes.locator('.job-glyph')).toBeVisible();
    await expect(setup.work.retryAsk.yes.locator('.lucide-rotate-cw')).toBeHidden();
    await page.keyboard.press('Escape');
    await expect(setup.work.retryAsk.root).toHaveCount(0);
    await expect(setup.work.retry).toBeFocused();
    expect((await projects.work(id, setupId)).retried).toBeNull();

    const restarted = await chats.opening(id, slug);
    await setup.work.retry.click();
    await setup.work.retryAsk.yes.click();
    const again = await restarted();
    // Retried, the tile is its line, as a done work item's: quiet, the triangle in the warning's
    // colour its icon, its title the link to its session log, with the focus Retry had.
    await expect(setup.root).toHaveAttribute('data-state', 'retried');
    await expect(setup.root).toHaveClass(/\bcollapsed\b/);
    await expect(setup.root).toHaveClass(/\bquiet\b/);
    await expect(setup.root).toHaveAttribute('data-actionable', 'false');
    for (const gone of [setup.work.retry, setup.work.row, setup.work.line, setup.work.sessionLog, setup.undo]) await expect(gone).toHaveCount(0);
    await expect(setup.lineTitle).toHaveText(SETUP);
    await expect(setup.lineTitle).toBeFocused();
    await expect(setup.lineKind).toHaveAttribute('title', 'Retried as a new job');
    await expect(setup.lineKind.locator('svg')).toHaveClass(/lucide-triangle-alert/);
    await expect(setup.lineKind).toHaveCSS('color', await warningText(page));

    const items = (await projects.timeline(id)).items;
    const retryId = items.find((item) => item.work?.pilots_own && item.id !== setupId)!.id;
    expect(items.at(-1)!.id).toBe(retryId);
    const { retried } = await projects.work(id, setupId);
    expect(retried!.id).toBe(retryId);
    await expect(setup.lineTime).toHaveText(await clock(page, retried!.at));
    // Done at the retry, cancelled by whoever retried it, with no Undo, it keeps its line as it
    // was drawn while it stayed open (F26.16).
    const { done } = items.find((item) => item.id === setupId)!;
    expect([done?.cause, done?.by?.handle, done?.undo]).toEqual(['cancelled', me.handle, false]);
    const retry = timeline.item(retryId);
    await expect(retry.title).toHaveText(SETUP);
    await expect(retry.root).toHaveAttribute('data-state', 'open');
    await expect(retry.work.running).toBeVisible();
    await expect(retry.work.retry).toHaveCount(0);

    // Its session log keeps how it failed, and says under it that it was retried, the words the
    // link to the retry's log, which takes its place.
    await setup.lineTitle.click();
    await expect(sessionLog.title).toHaveAttribute('title', `Session ${setupId}`);
    await expect(sessionLog.tail).toHaveAttribute('data-mark', 'failed');
    await expect(sessionLog.tail).toContainText('Failed');
    await expect(sessionLog.retried).toHaveText(`Retried as a new job · ${await clock(page, retried!.at)}`);
    await expect(sessionLog.retriedLink).toHaveText('Retried as a new job');
    await sessionLog.retriedLink.click();
    await expect(sessionLog.title).toHaveAttribute('title', `Session ${retryId}`);
    await expect(sessionLog.retried).toHaveCount(0);
    await page.keyboard.press('Escape');
    await expect(sessionLog.overlay).toHaveCount(0);

    await controller.finish(chats.store, again, 'success', 'The plan is written.');
    await expect(retry.root).toHaveAttribute('data-state', 'done');
    await expect(retry.work.retry).toHaveCount(0);
    await expect(sessionLog.retried).toHaveCount(0);
    await expect(setup.root).toHaveAttribute('data-state', 'retried');
  });

  test('dead at the quota wall, it offers no Retry while its nudge is owed; once there is quota again, the nudge carries it on, and it is done at that turn’s end', async ({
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
    const started = await chats.opening(id, slug);
    await definitionChat.create();
    const session = await started();
    const setupId = (await projects.timeline(id)).items.find((item) => item.work?.pilots_own)!.id;
    const setup = timeline.item(setupId);
    await expect(setup.work.running).toBeVisible();

    // The reading at its turn's end confirms the wall its stream shows.
    await controller.usage({ seven_day: 1 });
    await controller.play(chats.store, session, rawTurn('turn_wall'));
    await controller.finish(chats.store, session, 'error', LIMIT);
    await expect(setup.work.line).toHaveText(`Failed · ${LIMIT}`);
    await expect(setup.work.retry).toHaveCount(0);
    await expect(setup.work.resume).toHaveCount(0);
    expect((await projects.work(id, setupId)).nudge_owed).toBe(true);

    await controller.usage({ seven_day: 0.5 });
    await expect(setup.work.running).toBeVisible();
    await expect(setup.work.retry).toHaveCount(0);

    await controller.finish(chats.store, session, 'success', 'The plan is written.');
    await expect(setup.root).toHaveAttribute('data-state', 'done');
    await expect(setup.work.retry).toHaveCount(0);
  });
});

/** The ready box and what it holds, and the timeline it stands in, where they stand on the page. */
async function readyBoxes(timeline: TimelinePage) {
  const [box, button, line, feed] = await Promise.all(
    [timeline.ready.root, timeline.ready.resume, timeline.ready.line, timeline.root].map(async (each) => (await each.boundingBox())!),
  );
  return { box, button, line, feed };
}

test.describe('The pause at Create', () => {
  test('pausing while the setup runs, a work item placed meanwhile held; paused once its turn ends, the ready box at the timeline’s foot, gone at its Resume, which lets the work item go on; a person’s pause shows none; the Resume the job’s mark under the mouse', async ({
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
    // Create project's box, the last thing in the timeline: a border, as wide as what it holds and
    // centred, a small primary Resume with a play icon left of a muted line.
    await expect(timeline.rows.last()).toHaveAttribute('data-testid', 'timeline.ready');
    await expect(timeline.ready.resume).toHaveText('Resume');
    await expect(timeline.ready.resume).toHaveClass('btn btn-primary btn-sm');
    await expect(timeline.ready.resume.locator('.lucide-play')).toBeVisible();
    await expect(timeline.ready.line).toHaveText('The project is set up and ready to start.');
    await expect(timeline.ready.line).toHaveCSS('color', await cssColour(page, 'hsl(var(--muted-foreground))'));
    await expect(timeline.ready.root).toHaveCSS('border-top-style', 'solid');
    await expect(timeline.ready.root).toHaveCSS('border-top-width', '1px');
    const { box, button, line, feed } = await readyBoxes(timeline);
    const column = (await timeline.root.locator('.feed-inner').boundingBox())!;
    expect(Math.abs(box.x + box.width / 2 - (column.x + column.width / 2))).toBeLessThan(1);
    expect(button.x + button.width).toBeLessThanOrEqual(line.x);
    expect(box.width).toBeLessThan(line.x + line.width - button.x + 40);
    // A timeline shorter than the page: the box stands at its end, under the last item, not at the page's foot.
    expect(box.y + box.height).toBeLessThan(feed.y + feed.height - 100);
    expect(box.y).toBeGreaterThanOrEqual((await work.root.boundingBox())!.y + (await work.root.boundingBox())!.height);
    expect((await projects.list()).find((tab) => tab.id === id)!.badge.count).toBe(0);

    const resumed = waitTestEvent<FormTestEvent>(
      page,
      'form',
      (event) => event.formId === 'timeline.ready.resume' && event.phase === 'success' && event.fields?.project === id,
    );
    // It starts Pilot's work: under the mouse its play gives way to the job's mark (F59.3).
    await timeline.ready.resume.hover();
    await expect(timeline.ready.resume.locator('.job-glyph')).toBeVisible();
    await expect(timeline.ready.resume.locator('.lucide-play')).toBeHidden();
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

  test('the ready box sticks to the timeline’s foot, lifted by a shadow over what scrolls under it, and stands at the timeline’s end once scrolled there; on a phone too, its button above its line', async ({
    page,
    people,
    projects,
    projectHead,
    controller,
    chats,
    definitionChat,
    timeline,
    phoneTabs,
  }) => {
    const me = await people.signIn();
    const { id, slug } = await drafted({ page, projects, projectHead, controller, chats, definitionChat }, me.handle!);
    const started = await chats.opening(id, slug);
    await definitionChat.create();
    const session = await started();
    await controller.finish(chats.store, session, 'success', 'The plan is written.');
    await expect(timeline.ready.root).toBeVisible();
    const notices: string[] = [];
    for (let index = 0; index < 12; index += 1) {
      notices.push(await projects.place(id, { kind: 'notice', title: `Notice ${index + 1}`, text: 'A notice that takes\n\na few lines\n\nof the timeline.\n' }));
    }
    const last = timeline.item(notices[11]);
    await expect(last.root).toBeAttached();

    // At the timeline's end the box stands there, under the last item, over the column's padding.
    await expect.poll(() => timeline.fromEnd()).toBeLessThan(2);
    await expect(timeline.rows.last()).toHaveAttribute('data-testid', 'timeline.ready');
    let { box, feed } = await readyBoxes(timeline);
    let under = (await last.root.boundingBox())!;
    expect(box.y).toBeGreaterThanOrEqual(under.y + under.height);
    expect(Math.abs(feed.y + feed.height - (box.y + box.height) - 20)).toBeLessThan(1.5);
    await expect(timeline.ready.root).not.toHaveCSS('box-shadow', 'none');
    await expect(timeline.ready.root).toHaveCSS('background-color', await cssColour(page, 'hsl(var(--background))'));

    // Scrolled away from the end it stays at the foot, 12px up, over the items that scroll under it.
    await timeline.scrollToTop();
    await expect.poll(async () => (await readyBoxes(timeline)).box.y + (await readyBoxes(timeline)).box.height).toBeCloseTo(feed.y + feed.height - 12, 0);
    await expect(timeline.ready.resume).toBeInViewport();
    await expect(last.root).not.toBeInViewport();
    ({ box } = await readyBoxes(timeline));
    const covered = await page.evaluate(
      ([x, y]) => document.elementFromPoint(x, y)?.closest('[data-testid="timeline.ready"]') !== null,
      [box.x + box.width / 2, box.y + box.height / 2],
    );
    expect(covered).toBe(true);

    // On a phone: the same box, its button above its line, 12px over the timeline's foot at its end and away from it.
    await page.setViewportSize({ width: 390, height: 844 });
    await expect(phoneTabs.root).toBeVisible();
    await timeline.scrollToTop();
    await expect.poll(async () => {
      const now = await readyBoxes(timeline);
      return now.feed.y + now.feed.height - (now.box.y + now.box.height);
    }).toBeCloseTo(12 * PHONE_ZOOM, 0);
    const phone = await readyBoxes(timeline);
    expect(phone.button.y + phone.button.height).toBeLessThanOrEqual(phone.line.y);
    await timeline.root.evaluate((element) => element.scrollTo({ top: element.scrollHeight }));
    await expect.poll(() => timeline.fromEnd()).toBeLessThan(2);
    ({ box, feed } = await readyBoxes(timeline));
    under = (await last.root.boundingBox())!;
    expect(box.y).toBeGreaterThanOrEqual(under.y + under.height);
    expect(Math.abs(feed.y + feed.height - (box.y + box.height) - 12 * PHONE_ZOOM)).toBeLessThan(1.5);
  });
});
