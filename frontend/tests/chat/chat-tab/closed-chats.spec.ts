/**
 * The side panel's Chat tab (F130.1, F113, F98.3): with no chat open the latest closed one shows
 * above "Chat closed · <time>", and the next message starts a new chat below it; "Load previous" at
 * the top loads the chat before above what is in view and leaves the view where it is (F130.1,
 * C10). How far back it shows is kept in the page, by the project, back from another project or
 * tab, and a reload starts from the latest (C9); a chat opened since it last showed has it show the
 * latest alone, the list the page last read included (C11). Nothing stands in it while its read is
 * under way, and "The chat did not load." where it fails (F113). On a phone it is the same column,
 * the composer over its foot (F98.3; the composer's own specs: composer.spec.ts).
 */

import type { Request } from '@playwright/test';
import type { components } from '@/lib/api/generated/types';
import { test, expect } from '../../support/fixtures';
import { expectConsoleError, makeUnique } from '../../support/helpers';
import type { Chats } from '../../support/chats';
import type { Controller } from '../../support/controller';
import { slowNetwork } from '../../support/network';
import { DrawnBar } from '../../support/scroll-bar';
import { projectAddress, type Projects } from '../../support/projects';
import { PHONE_ZOOM } from '../../support/screen';
import { ZONE, clock, text, linkTo, saidAsMarkdown, expectMarkdown, EMPTY, LONG } from './support';

test.use({ timezoneId: ZONE });

type ProjectList = components['schemas']['ProjectListResponseSchema.e86ccd6'];

const TENT = ['The dome, pitch by pitch:', '', ...Array.from({ length: 30 }, (_, index) => `${index + 1}. Pitch ${index + 1}, by the lake.`)].join('\n');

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

test.describe('The Chat tab’s closed chats', () => {
  test.use({ viewport: { width: 1280, height: 600 } });

  test('shows a closed chat above “Chat closed · <time>” and the next message’s chat below it; opened again, the latest alone, “Load previous” loading the chat before above what is in view and leaving the view where it is', { tag: '@core' }, async ({
    page,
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
    await controller.play(chats.store, first.session, [text('route', LONG)]);
    await controller.finish(chats.store, first.session, 'success', LONG);
    await expect(chat.replyEnds).toHaveCount(1);

    // Finish closes the chat; after Reopen the next message starts another, below the line.
    await projects.transition(project, 'finished');
    const [closed] = (await chats.list(project)).chats;
    await expect(chat.closed).toHaveText(`Chat closed · ${clock(closed!.closed_at!)}`);
    await projects.transition(project, 'reopened');
    const second = await chats.start(project, 'And the tent?');
    // Taller than the view: a chat shorter than it stands at the view's top, where no scroll can
    // hold it while the chat before loads above it.
    await controller.play(chats.store, second.session, [text('tent', TENT)]);
    await controller.finish(chats.store, second.session, 'success', TENT);
    await expect(chat.messageTexts).toHaveText(['Plan the route.', 'And the tent?']);
    await expect(chat.lines.and(chat.root.getByTestId('chat.closed').or(chat.messages))).toHaveCount(3);
    // Read in one layout: the view still follows the reply to its end, and three reads apart
    // straddle a scroll.
    const parts = await Promise.all([chat.messages.first(), chat.closed, chat.messages.last()].map((each) => each.elementHandle()));
    const [above, line, below] = await page.evaluate((each) => each.map((part) => part!.getBoundingClientRect().y), parts);
    expect(above).toBeLessThan(line!);
    expect(line).toBeLessThan(below!);
    await expect(chat.before).toHaveCount(0);

    // Opened again: the latest chat alone, the one before behind *load more*.
    await timeline.open(project);
    await expect(chat.texts).toHaveCount(1);
    await expect(chat.texts).toContainText('Pitch 30, by the lake.');
    await expect(chat.messageTexts).toHaveText(['And the tent?']);
    await expect(chat.closed).toHaveCount(0);
    await expect(chat.before).toHaveText('Load previous');
    // Opened at its end: the reader scrolls up to the button.
    await chat.body.hover();
    await page.mouse.wheel(0, -100_000);
    await expect.poll(() => chat.body.evaluate((body) => body.scrollTop)).toBe(0);
    const at = await chat.top(chat.messages.first());

    await chat.before.click();
    await expect(chat.messageTexts).toHaveText(['Plan the route.', 'And the tent?']);
    await expect(chat.texts.first()).toContainText('Stage 30, by the lake.');
    await expect(chat.closed).toHaveCount(1);
    await expect(chat.before).toHaveCount(0);
    await expect.poll(async () => Math.abs((await chat.top(chat.messages.last())) - at)).toBeLessThanOrEqual(1);
    expect(await chat.top(chat.messages.first())).toBeLessThan(0);
  });

  test('lets go of the place “Load previous” keeps on a drag of its drawn bar: what arrives after grows under the view', async ({
    page,
    people,
    projects,
    controller,
    timeline,
    chat,
    chats,
  }) => {
    const me = await people.signIn();
    const project = await projects.make({ name: makeUnique('Dragged'), members: [me.handle!] });
    const first = await chats.start(project, 'Plan the route.');
    await controller.play(chats.store, first.session, [text('route', LONG)]);
    await controller.finish(chats.store, first.session, 'success', LONG);
    await chats.idle(project);
    await projects.transition(project, 'finished');
    await projects.transition(project, 'reopened');
    const second = await chats.start(project, 'And the tent?');
    await controller.play(chats.store, second.session, [text('tent', TENT)]);
    await controller.finish(chats.store, second.session, 'success', TENT);
    await chats.idle(project);

    await timeline.open(project);
    await expect(chat.messageTexts).toHaveText(['And the tent?']);
    await chat.body.hover();
    await page.mouse.wheel(0, -100_000);
    await expect.poll(() => chat.body.evaluate((body) => body.scrollTop)).toBe(0);
    const at = await chat.top(chat.messages.first());
    await chat.before.click();
    await expect(chat.texts.first()).toContainText('Stage 30, by the lake.');
    await expect.poll(async () => Math.abs((await chat.top(chat.messages.last())) - at)).toBeLessThanOrEqual(1);

    const bar = new DrawnBar(page, chat.body, 'chat.scrollbar');
    const scrollTop = () => chat.body.evaluate((body) => body.scrollTop);
    const held = await scrollTop();
    await bar.drag(page, 40);
    await expect.poll(scrollTop).toBeGreaterThan(held + 100);
    const dragged = await scrollTop();
    await chats.send(project, 'And the boat?');
    await expect(chat.messageTexts).toHaveText(['Plan the route.', 'And the tent?', 'And the boat?']);
    await page.evaluate(() => new Promise((drawn) => requestAnimationFrame(() => requestAnimationFrame(drawn))));
    expect(await scrollTop()).toBe(dragged);
  });

  test('keeps the chats loaded before while the page lives: back from the Documents tab or another project they show again, and after a reload the latest alone', async ({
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
    const name = makeUnique('Kept');
    const project = await projects.make({ name, members: [me.handle!] });
    const other = makeUnique('Elsewhere');
    const otherId = await projects.make({ name: other, members: [me.handle!] });
    await closedThenOpen({ projects, controller, chats }, project);
    await timeline.open(project);
    await expect(chat.messageTexts).toHaveText(['And the tent?']);
    await chat.before.click();
    await expect(chat.messageTexts).toHaveText(['Plan the route.', 'And the tent?']);

    await panel.documentsTab.click();
    await expect(chat.root).toHaveCount(0);
    await chat.tab.click();
    await expect(chat.replyEnds).toHaveCount(2);
    await expect(chat.messageTexts).toHaveText(['Plan the route.', 'And the tent?']);
    await expect(chat.closed).toHaveCount(1);
    await expect(chat.before).toHaveCount(0);

    await projectList.tab(other).click();
    await expect(page).toHaveURL(projectAddress(otherId));
    await expect(projectHead.name).toHaveText(other);
    await projectList.tab(name).click();
    await expect(page).toHaveURL(projectAddress(project));
    await expect(chat.replyEnds).toHaveCount(2);
    await expect(chat.messageTexts).toHaveText(['Plan the route.', 'And the tent?']);
    await expect(chat.before).toHaveCount(0);

    await page.reload();
    await expect(chat.replyEnds).toHaveCount(1);
    await expect(chat.messageTexts).toHaveText(['And the tent?']);
    await expect(chat.before).toHaveText('Load previous');
  });

  test('opened again after a chat opened while it did not show shows that chat alone: from another project, on the list as the page last read it, and from the Documents tab, on the list read meanwhile', async ({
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

    // Away on another project, its list no longer read, the chat closes and another opens. The
    // project lists' read that has it finished is the page's word that it heard of the project's
    // change, after which the list it holds is read again once it shows.
    await projectList.tab(other).click();
    await expect(page).toHaveURL(projectAddress(otherId));
    await expect(projectHead.name).toHaveText(other);
    const heard = page.waitForResponse(
      async (response) =>
        new URL(response.url()).pathname === '/api/projects' &&
        response.request().method() === 'GET' &&
        ((await response.json()) as ProjectList).projects.some((each) => each.id === project && each.finished_at !== null),
    );
    await projects.transition(project, 'finished');
    await heard;
    await projects.transition(project, 'reopened');
    const third = await chats.start(project, 'And the stove?');
    await controller.play(chats.store, third.session, [text('stove', 'The gas one.')]);
    await controller.finish(chats.store, third.session, 'success', 'The gas one.');

    // Back, on the list as the page last read it: what it shows waits for the read its opening makes.
    await projectList.tab(name).click();
    await expect(page).toHaveURL(projectAddress(project));
    await expect(chat.replyEnds).toHaveCount(1);
    await expect(chat.messageTexts).toHaveText(['And the stove?']);
    await expect(chat.closed).toHaveCount(0);
    await expect(chat.before).toHaveText('Load previous');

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

  test('back while its list is read draws the chats it left where the project did not change while away, and none of them where it did: then the chat that opened, alone', async ({
    page,
    people,
    projects,
    controller,
    timeline,
    projectList,
    projectHead,
    chat,
    chats,
  }) => {
    const me = await people.signIn();
    const name = makeUnique('Read back');
    const project = await projects.make({ name, members: [me.handle!] });
    const other = makeUnique('Elsewhere');
    const otherId = await projects.makeWithSession({ name: other, members: [me.handle!] });
    const storm = await projects.place(otherId, { kind: 'notice', title: 'Storm', text: 'A storm comes.\n' });
    await closedThenOpen({ projects, controller, chats }, project);
    const left = (await chats.list(project)).chats.map((each) => each.id);
    await timeline.open(project);
    await chat.before.click();
    await expect(chat.messageTexts).toHaveText(['Plan the route.', 'And the tent?']);

    /**
     * The chats the page set out to draw, each by a request for its stream or its records, before
     * its next read of the project's list of chats was answered.
     */
    const drawnBeforeRead = (): Promise<string[]> => {
      const drawn = new Set<string>();
      const onRequest = (request: Request) => {
        const chatId = /^\/api\/sessions\/([^/]+)\/(?:stream|records)$/.exec(new URL(request.url()).pathname)?.[1];
        if (chatId !== undefined) drawn.add(chatId);
      };
      page.on('request', onRequest);
      return page
        .waitForResponse((response) => response.request().method() === 'GET' && new URL(response.url()).pathname === `/api/projects/${project}/chats`)
        .then(() => {
          page.off('request', onRequest);
          return [...drawn].sort();
        });
    };

    // Away, a write of this page's own marks every list it holds to be read again, with no event
    // naming the project. Back, each request taking a second and a half, the chats left are drawn
    // while the list is read.
    await projectList.tab(other).click();
    await expect(page).toHaveURL(projectAddress(otherId));
    await timeline.item(storm).read.click();
    await expect(timeline.item(storm).root).toHaveAttribute('data-state', 'done');
    let restore = await slowNetwork(page, 1_500);
    let drawn = drawnBeforeRead();
    await projectList.tab(name).click();
    expect(await drawn).toEqual([...left].sort());
    await restore();
    await expect(chat.messageTexts).toHaveText(['Plan the route.', 'And the tent?']);
    await expect(chat.closed).toHaveCount(1);

    // Away again, the chat closes and another opens, the lists' read that has the project finished
    // the page's word that it heard of the change. Back, none of the chats left is drawn while the
    // list is read, and then the chat that opened, alone.
    await projectList.tab(other).click();
    await expect(page).toHaveURL(projectAddress(otherId));
    await expect(projectHead.name).toHaveText(other);
    const heard = page.waitForResponse(
      async (response) =>
        new URL(response.url()).pathname === '/api/projects' &&
        response.request().method() === 'GET' &&
        ((await response.json()) as ProjectList).projects.some((each) => each.id === project && each.finished_at !== null),
    );
    await projects.transition(project, 'finished');
    await heard;
    await projects.transition(project, 'reopened');
    const third = await chats.start(project, 'And the stove?');
    await controller.play(chats.store, third.session, [text('stove', 'The gas one.')]);
    await controller.finish(chats.store, third.session, 'success', 'The gas one.');

    restore = await slowNetwork(page, 1_500);
    drawn = drawnBeforeRead();
    await projectList.tab(name).click();
    expect(await drawn).toEqual([]);
    await restore();
    await expect(chat.messageTexts).toHaveText(['And the stove?']);
    await expect(chat.closed).toHaveCount(0);
    await expect(chat.before).toHaveText('Load previous');
  });
});

test.describe('The Chat tab’s read', () => {
  test('draws nothing while it is on its way, then says what to ask where the project has no chat', async ({
    page,
    people,
    projects,
    projectList,
    timeline,
    chat,
  }) => {
    const me = await people.signIn();
    const name = makeUnique('Pending');
    const project = await projects.make({ name, members: [me.handle!] });
    const other = await projects.make({ name: makeUnique('Elsewhere'), members: [me.handle!] });
    // The panel left open on the Chat tab, the project opens with it: the list's first read is the tab's.
    await timeline.open(project);
    await expect(chat.root).toBeVisible();
    await timeline.open(other);

    const restore = await slowNetwork(page, 1_000);
    const read = chat.read();
    await projectList.tab(name).click();
    await expect(chat.root).toBeVisible();
    await expect(chat.empty).toHaveCount(0);
    await expect(chat.failed).toHaveCount(0);
    await expect(chat.lines).toHaveCount(0);

    await read;
    await restore();
    await expect(chat.empty).toHaveText(EMPTY);
    await expect(chat.failed).toHaveCount(0);
  });

  test('says “The chat did not load.” where it fails, and draws the chat once a later read lands', async ({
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

test.describe('The Chat tab on a phone', () => {
  test.use({ viewport: { width: 390, height: 844 } });

  test('is the same column, between the head and the tabs at the bottom: the message on the right, the reply bare from the left, nothing more collapsed', async ({
    people,
    projects,
    controller,
    timeline,
    panel,
    chat,
    chats,
    phoneTabs,
  }) => {
    const me = await people.signIn();
    const project = await projects.make({ name: makeUnique('Phone'), members: [me.handle!] });
    const { session } = await chats.start(project, 'Which tent do we take?');
    await controller.play(chats.store, session, [text('one', 'The dome is lighter.')]);
    await controller.finish(chats.store, session, 'success', 'The dome is lighter.');
    await timeline.open(project);
    await phoneTabs.tab('chat').click();

    await expect(chat.messageTexts).toHaveText(['Which tent do we take?']);
    await expect(chat.texts).toHaveText(['The dome is lighter.']);
    await expect(chat.days).toHaveCount(1);
    await expect(chat.messageEnds).toHaveCount(1);
    await expect(chat.replyEnds).toHaveCount(1);
    const [side, message, reply] = await Promise.all([panel.root, chat.messageTexts.first(), chat.texts.first()].map(async (each) => (await each.boundingBox())!));
    expect(side.x).toBe(0);
    expect(side.width).toBeCloseTo(390, 0);
    expect(message.x + message.width).toBeGreaterThan(390 - 40);
    expect(message.x).toBeGreaterThan(390 * 0.09);
    expect(reply.x).toBeLessThan(32);
    // The composer over its foot, across the column, over the tabs.
    const [composer, tabs] = await Promise.all([chat.composer.boundingBox(), phoneTabs.root.boundingBox()]);
    expect(composer!.x).toBe(0);
    expect(composer!.width).toBeCloseTo(side.width, 0);
    expect(composer!.y + composer!.height).toBeCloseTo(side.y + side.height, 0);
    expect(side.y + side.height).toBeCloseTo(tabs!.y, 0);
  });

  test('draws a person’s words as Markdown, as off a phone, a long word wrapping inside the bubble', async ({
    backendUrl,
    links,
    people,
    projects,
    timeline,
    chat,
    chats,
    phoneTabs,
  }) => {
    await links.set({ ticket_url_template: `${backendUrl}/tickets/{id}` });
    const me = await people.signIn();
    const project = await projects.makeWithSession({ name: makeUnique('Said on a phone'), members: [me.handle!] });
    const tent = await projects.place(project, { kind: 'notice', title: 'Which tent we take', text: 'A notice.\n' });
    const { seq } = await projects.item(project, tent);
    const long = `https://example.com/${'a'.repeat(120)}`;
    await chats.start(project, `${saidAsMarkdown(linkTo(project, `items/${seq}`))}\n\nThe list: ${long}`);
    await timeline.open(project);
    await phoneTabs.tab('chat').click();

    const message = chat.messageTexts.first();
    await expectMarkdown(message, backendUrl);
    const [bubble, link] = await Promise.all([message.boundingBox(), message.getByRole('link', { name: long }).boundingBox()]);
    expect(bubble!.x + bubble!.width).toBeLessThanOrEqual(390);
    expect(link!.x + link!.width).toBeLessThanOrEqual(bubble!.x + bubble!.width);
  });

  test('stays at its end when its view gets shorter, as under the keyboard, a reply read to its last line still in view; a reader who scrolled away keeps their place', async ({
    page,
    people,
    projects,
    controller,
    timeline,
    chat,
    chats,
    phoneTabs,
  }) => {
    const me = await people.signIn();
    const project = await projects.make({ name: makeUnique('Keyboard'), members: [me.handle!] });
    const { session } = await chats.start(project, 'Which route do we take?');
    await controller.play(chats.store, session, [text('route', LONG), text('end', 'The lake route it is.')]);
    await controller.finish(chats.store, session, 'success', 'The lake route it is.');
    await timeline.open(project);
    await phoneTabs.tab('chat').click();
    await expect(chat.replyEnds).toHaveCount(1);
    const view = () => chat.body.evaluate((body) => ({ height: body.clientHeight, top: body.scrollTop, fromBottom: body.scrollHeight - body.scrollTop - body.clientHeight }));
    await expect.poll(async () => (await view()).fromBottom).toBeLessThanOrEqual(1);
    const tall = (await view()).height;

    // The keyboard opens: the page, and the chat's view with it, is 300 px of the window's shorter.
    await page.setViewportSize({ width: 390, height: 544 });
    await expect.poll(async () => Math.abs((await view()).height - (tall - 300 / PHONE_ZOOM))).toBeLessThanOrEqual(1);
    await expect.poll(async () => (await view()).fromBottom).toBeLessThanOrEqual(1);
    await expect(chat.replyEnds.last()).toBeInViewport({ ratio: 1 });
    // It closes: the view, taller again, is at its end still.
    await page.setViewportSize({ width: 390, height: 844 });
    await expect.poll(async () => (await view()).height).toBe(tall);
    await expect.poll(async () => (await view()).fromBottom).toBeLessThanOrEqual(1);

    // Scrolled away, the view keeps its place: its top line stays, and its end goes out of view.
    await chat.body.hover();
    const letGo = chat.sticky(false);
    await page.mouse.wheel(0, -400);
    await letGo;
    const before = await view();
    expect(before.fromBottom).toBeGreaterThan(300);
    await page.setViewportSize({ width: 390, height: 544 });
    await expect.poll(async () => Math.abs((await view()).height - (tall - 300 / PHONE_ZOOM))).toBeLessThanOrEqual(1);
    await page.evaluate(() => new Promise((drawn) => requestAnimationFrame(() => requestAnimationFrame(drawn))));
    const after = await view();
    expect(after.top).toBe(before.top);
    expect(Math.abs(after.fromBottom - (before.fromBottom + 300 / PHONE_ZOOM))).toBeLessThanOrEqual(1);
  });
});
