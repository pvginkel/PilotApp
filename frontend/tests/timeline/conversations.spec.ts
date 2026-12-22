/**
 * A conversation with Pilot on its project's timeline (F150.24), where it opened and never moving:
 * no item, but among the rows, starting no step divider and ending no step, and splitting a run of
 * work items it stands in; before one of Pilot's jobs, which is no line, where that job falls among
 * the lines; on a finished project above the Finished divider when it opened before the finish,
 * under the archive question when after it. While open, a box as a running work item's: the
 * phone-incoming icon and "Conversation", the caller's environment in a work item's env chip, going
 * nowhere, on a phone its icon alone with its popover, the session, the pulse with the running time
 * and Stop while Pilot answers, Stop taken at once, and the title under the
 * head, moving with each message; it comes in at the foot, flashing, and follows each move live.
 * Once closed, a done item's line, never quiet: its icon, its title and the time it closed, Open
 * under the mouse. Its title and Open open its transcript; on a phone Open leaves the line and a
 * tap on it opens the transcript. It never folds, carries no Discuss and no Undo, and is never an
 * ask: no count in the badge or in "N open above".
 */

import type { Locator, Page } from '@playwright/test';
import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';
import type { Projects } from '../support/projects';
import { conversationAddress } from '../support/page-objects/conversation-page';

const ZONE = 'Europe/Amsterdam';
test.use({ timezoneId: ZONE });
const clock = (at: string) => new Intl.DateTimeFormat('en-GB', { hour: '2-digit', minute: '2-digit', timeZone: ZONE }).format(new Date(at));

const KUBECODER = 'https://kubecoder.example';
const QUESTION = '```question id=Q1\n```\n';

// An invented line in `claude`'s shapes (backend/tests/fixtures/raw/).
const text = (id: string, words: string) =>
  JSON.stringify({
    type: 'assistant',
    message: { id: `msg_${id}`, content: [{ type: 'text', text: words }] },
    parent_tool_use_id: null,
    session_id: '5c1f8e2a-7d4b-4a93-9e06-2b8f3d7c1a64',
  });

/** The mouse off every line, on the top bar. */
const away = (page: Page) => page.mouse.move(1, 1);

const fontSize = (locator: Locator) => locator.evaluate((element) => getComputedStyle(element).fontSize);

/** The rows but the day dividers and the opening, each as its test id and its text. */
async function rowsOf(timeline: { rowsRead: () => Promise<[string, string][]> }): Promise<[string, string][]> {
  return (await timeline.rowsRead()).filter(([kind]) => kind !== 'timeline.divider.day' && kind !== 'timeline.opening');
}

/** The job a close of Pilot's question placed, once placed. */
async function jobIn(projects: Projects, project: string): Promise<string> {
  const job = async () => (await projects.timeline(project)).items.find((item) => item.work?.pilots_own)?.id;
  await expect.poll(job).toBeDefined();
  return (await job())!;
}

/** Returns once Pilot no longer answers in the conversation, as the timeline reads it. */
async function idle(projects: Projects, project: string, conversationId: string): Promise<void> {
  await expect.poll(async () => (await projects.timeline(project)).conversations.find((each) => each.id === conversationId)?.answering).toBe(false);
}

test.describe('A conversation on the timeline', () => {
  test('comes in at the foot as a box, flashing — the icon and Conversation, the environment’s chip going nowhere, the session, the pulse with its running time and Stop, its title opening its transcript — never folding, with no Discuss and no count in the badge; its Stop is taken at once, its title moves with each message, and closed it is a done item’s line, never quiet, Open under the mouse', async ({
    page,
    people,
    projects,
    projectList,
    links,
    controller,
    chats,
    timeline,
    conversations,
    conversation,
    deploymentSse,
  }) => {
    await links.set({ environment_link_base_url: KUBECODER });
    const me = await people.signIn();
    const name = makeUnique('Box');
    const project = await projects.makeWithSession({ name, members: [me.handle!] });
    const ask = await projects.place(project, { kind: 'question', title: 'Which lake?', text: QUESTION });
    await timeline.open(project);
    await deploymentSse.ensureConnected();
    await expect(projectList.badge(name)).toHaveText('1');

    const { caller } = await conversations.caller('RecipeBox-2', 'ui-sweep-triage');
    const { conversation: id, session } = await caller.start(project, 'How is the fix going?');
    const box = timeline.conversation(id);
    await expect(box.root).toHaveClass(/\bfresh\b/);
    expect((await rowsOf(timeline)).at(-1)).toEqual(['timeline.conversation', expect.stringContaining('How is the fix going?')]);
    await expect(box.root).toHaveAttribute('data-state', 'open');
    await expect(box.root).toHaveClass(/\bopen\b/);
    await expect(box.kind).toHaveText('Conversation');
    await expect(box.kind.locator('svg.lucide-phone-incoming')).toHaveCount(1);
    // A work item's env chip, its name and its tooltip, going nowhere though environments link (F93).
    await expect(box.environment).toHaveText('RecipeBox-2');
    await expect(box.environment).toHaveAttribute('title', 'RecipeBox-2');
    await expect(box.environment).toHaveClass(/\bchip\b.*\benv\b/);
    await expect(box.head.locator('a, [role="link"]')).toHaveCount(0);
    await expect(box.environmentIcon).toBeHidden();
    await expect(box.session).toHaveText('ui-sweep-triage');
    await expect(box.live.locator('.pulse')).toBeVisible();
    await expect(box.running).toHaveText('0m');
    await expect(box.stop).toHaveAttribute('title', 'Stop Pilot’s answer');
    await expect(box.title).toHaveText('How is the fix going?');
    // It neither folds nor is discussed, and it is no ask.
    await expect(box.root.locator('button.kind')).toHaveCount(0);
    await expect(box.root.getByTitle('Fold, for everyone')).toHaveCount(0);
    await expect(box.root.getByRole('button', { name: 'Discuss' })).toHaveCount(0);
    await expect(box.root).not.toHaveAttribute('data-actionable');
    await expect(projectList.badge(name)).toHaveText('1');

    await expect(box.title).toHaveAttribute('href', conversationAddress(project, id));
    await box.title.click();
    await expect(page).toHaveURL(conversationAddress(project, id));
    await expect(conversation.title).toHaveText('Conversation');
    await conversation.close.click();
    await expect(conversation.overlay).toHaveCount(0);

    await controller.play(chats.store, session, [text('one', 'Two tests to go.')]);
    const stopped = conversation.stopped();
    await box.stop.click();
    await stopped;
    await expect(box.stop).toHaveCount(0);
    await expect(box.live).toHaveCount(0);
    await expect(page.getByRole('dialog', { name: 'Stop' })).toHaveCount(0);
    await expect(box.root).toHaveAttribute('data-state', 'open');

    await caller.settled(id);
    await caller.send(id, 'And the lint?');
    await expect(box.title).toHaveText('And the lint?');
    await expect(box.stop).toBeVisible();
    await chats.working(session);
    await controller.finish(chats.store, session, 'success', 'Clean.');
    await expect(box.stop).toHaveCount(0);
    await expect(box.live).toHaveCount(0);
    await expect(box.title).toHaveText('And the lint?');

    await caller.end(id);
    await expect(box.root).toHaveAttribute('data-state', 'closed');
    await expect(box.root).toHaveClass(/\bcollapsed\b/);
    await expect(box.root).not.toHaveClass(/\bquiet\b/);
    const closedAt = (await projects.timeline(project)).conversations.find((each) => each.id === id)!.closed_at!;
    await expect(box.lineKind.locator('svg.lucide-phone-incoming')).toHaveCount(1);
    await expect(box.lineTitle).toHaveText('And the lint?');
    await expect(box.lineTitle).toHaveAttribute('href', conversationAddress(project, id));
    await expect(box.lineTime).toHaveText(clock(closedAt));
    await expect(box.line.getByRole('button', { name: 'Undo' })).toHaveCount(0);
    await expect(box.line.getByRole('button', { name: 'Discuss' })).toHaveCount(0);

    // A done item's weight: its line is drawn as the answered question's.
    await projects.answer(ask, 'Q1', 'North');
    const answered = timeline.item(ask);
    await expect(answered.root).toHaveAttribute('data-state', 'done');
    expect(await fontSize(box.line)).toBe(await fontSize(answered.line));
    expect(await fontSize(box.lineTime)).toBe(await fontSize(answered.lineTime));
    await expect(projectList.badge(name)).toHaveCount(0);

    await away(page);
    await expect(box.open).toBeHidden();
    await box.line.hover();
    await expect(box.open).toBeVisible();
    await expect(box.open).toHaveAttribute('title', 'Open the transcript');
    await box.open.click();
    await expect(page).toHaveURL(conversationAddress(project, id));
    await expect(conversation.state).toHaveText('· Closed');
  });

  test('stands where it opened among the rows, starting no step divider and ending no step, and splitting a run of work items it stands in', async ({
    people,
    projects,
    timeline,
    conversations,
  }) => {
    const me = await people.signIn();
    const project = await projects.makeWithSession({
      name: makeUnique('Rows'),
      members: [me.handle!],
      tasks: [
        { id: 'build', title: 'Build the card', status: 'in_progress' },
        { id: 'ship', title: 'Ship it', status: 'pending' },
      ],
    });
    await projects.place(project, { kind: 'notice', title: 'Built one', text: '---\nstep: build\n---\n\nOne.\n' });
    const brief = { brief: 'Survey.', cwd: '/work/Example' };
    const building = await projects.startWork(project, { title: 'Building', step: 'build', ...brief });
    // A start still writing can deadlock against the next placement (close-out B11).
    await expect.poll(async () => (await projects.work(project, building)).state).toBe('running');
    const { caller } = await conversations.caller('RecipeBox-2');
    await caller.start(project, 'Is the build green?');
    const shipping = await projects.startWork(project, { title: 'Shipping', step: 'ship', ...brief });
    await expect.poll(async () => (await projects.work(project, shipping)).state).toBe('running');
    // Between two lines of one step: the line after it starts no step divider.
    await caller.start(project, 'Is it out yet?');
    await projects.place(project, { kind: 'notice', title: 'Shipped', text: '---\nstep: ship\n---\n\nTwo.\n' });
    await timeline.open(project);

    expect(await rowsOf(timeline)).toEqual([
      ['timeline.divider.step', 'Build the card'],
      ['timeline.item', expect.stringContaining('Built one')],
      ['timeline.item', expect.stringContaining('Building')],
      ['timeline.conversation', expect.stringContaining('Is the build green?')],
      ['timeline.divider.step', 'Ship it'],
      ['timeline.item', expect.stringContaining('Shipping')],
      ['timeline.conversation', expect.stringContaining('Is it out yet?')],
      ['timeline.item', expect.stringContaining('Shipped')],
    ]);
  });

  test('placed before one of Pilot’s jobs, which is no line, stands where the job falls among the lines, and a line that comes later comes in under it', async ({
    people,
    projects,
    chats,
    controller,
    timeline,
    conversations,
    deploymentSse,
  }) => {
    const me = await people.signIn();
    const project = await projects.make({ name: makeUnique('Before a job'), members: [me.handle!] });
    const question = await projects.place(project, { kind: 'question', title: 'Which lake?', text: QUESTION, by_pilot: true });
    const { caller } = await conversations.caller('RecipeBox-2');
    const { conversation: id, session: talk } = await caller.start(project, 'Which lake did we pick?');
    await controller.finish(chats.store, talk, 'success', 'Not yet.');
    await idle(projects, project, id);
    const started = await chats.opening(project);
    await projects.answer(question, 'Q1', 'Lake Como');
    const job = await started();
    const jobId = await jobIn(projects, project);
    expect((await projects.timeline(project)).conversations.map((each) => each.before)).toEqual([jobId]);
    await timeline.open(project);
    await deploymentSse.ensureConnected();

    await expect(timeline.item(jobId).root).toHaveCount(0);
    expect((await rowsOf(timeline)).slice(-2)).toEqual([
      ['timeline.item', expect.stringContaining('Which lake?')],
      ['timeline.conversation', expect.stringContaining('Which lake did we pick?')],
    ]);

    const later = await projects.place(project, { kind: 'notice', title: 'Later', text: 'Later.\n' });
    await expect(timeline.item(later).root).toBeVisible();
    expect((await rowsOf(timeline)).slice(-3)).toEqual([
      ['timeline.item', expect.stringContaining('Which lake?')],
      ['timeline.conversation', expect.stringContaining('Which lake did we pick?')],
      ['timeline.item', expect.stringContaining('Later')],
    ]);
    await controller.finish(chats.store, job, 'success', 'Nothing is next.');
  });

  test('on a finished project, opened before the finish, stands at the rows’ end above the Finished divider, closed; opened after it, under the archive question', async ({
    people,
    projects,
    timeline,
    conversations,
  }) => {
    const me = await people.signIn();
    const project = await projects.makeWithSession({ name: makeUnique('Finished'), members: [me.handle!] });
    const { caller } = await conversations.caller('RecipeBox-2');
    const { conversation: before } = await caller.start(project, 'Are we done?');
    await projects.transition(project, 'finished');
    const { conversation: after } = await caller.start(project, 'Anything left?');
    const read = await projects.timeline(project);
    expect(read.conversations.map((each) => each.before)).toEqual([read.archive_question, null]);
    await timeline.open(project);

    expect((await rowsOf(timeline)).slice(-4).map(([kind]) => kind)).toEqual([
      'timeline.conversation',
      'timeline.divider.finished',
      'timeline.item',
      'timeline.conversation',
    ]);
    await expect(timeline.rows.nth(-4)).toHaveAttribute('data-conversation-id', before);
    await expect(timeline.rows.nth(-2)).toHaveAttribute('data-item-id', read.archive_question!);
    await expect(timeline.rows.nth(-1)).toHaveAttribute('data-conversation-id', after);
    await expect(timeline.conversation(before).root).toHaveAttribute('data-state', 'closed');
    await expect(timeline.conversation(after).root).toHaveAttribute('data-state', 'open');
  });
});

test.describe('A conversation on a short timeline', () => {
  test.use({ viewport: { width: 1280, height: 600 } });

  test('adds nothing to “N open above” while it is scrolled out above', async ({ people, projects, timeline, conversations }) => {
    const me = await people.signIn();
    const project = await projects.makeWithSession({ name: makeUnique('Above'), members: [me.handle!] });
    const first = await projects.place(project, { kind: 'question', title: 'First ask', text: QUESTION });
    const { caller } = await conversations.caller('RecipeBox-2');
    const { conversation: id } = await caller.start(project, 'Is the stock on?');
    for (let index = 0; index < 14; index += 1) {
      const ask = await projects.place(project, { kind: 'question', title: `Answered ${index + 1}`, text: QUESTION });
      await projects.answer(ask, 'Q1', 'Yes');
    }
    await timeline.open(project);
    await expect.poll(() => timeline.fromEnd()).toBeLessThan(2);

    await expect(timeline.conversation(id).root).toHaveAttribute('data-state', 'open');
    await expect(timeline.conversation(id).root).not.toBeInViewport();
    await expect(timeline.openAbove).toHaveText('1 open above');
    await timeline.openAbove.click();
    await expect(timeline.item(first).root).toBeInViewport();
    await expect(timeline.openAbove).toHaveCount(0);
  });
});

test.describe('A conversation on a phone', () => {
  test.use({ viewport: { width: 390, height: 844 }, hasTouch: true });

  test('open, its box shows the environment as its icon alone, a button named after the environment that links nowhere, sitting on the head’s text as the kind’s icon does, whose tap shows the full name in a popover under it, closed by a tap outside it, Esc and the icon', async ({
    page,
    people,
    projects,
    links,
    timeline,
    conversations,
  }) => {
    await links.set({ environment_link_base_url: KUBECODER });
    const me = await people.signIn();
    const project = await projects.make({ name: makeUnique('Phone'), members: [me.handle!] });
    const { caller } = await conversations.caller('RecipeBox-2', 'ui-sweep-triage');
    const { conversation: id } = await caller.start(project, 'How is the fix going?');
    await timeline.open(project);
    const { head, kind, environment: chip, environmentIcon: icon, environmentPopover: popover } = timeline.conversation(id);

    await expect(icon.locator('svg')).toBeVisible();
    await expect(icon).toHaveAccessibleName('RecipeBox-2');
    await expect(icon).toHaveAttribute('aria-expanded', 'false');
    await expect(head.locator('a, [role="link"]')).toHaveCount(0);
    await expect(chip.locator('.chip-label')).toBeHidden();
    expect((await chip.boundingBox())!.width).toBeLessThan(30);
    // Its icon sits on the head's text as the kind's does, lowered once and not twice.
    const middle = async (svg: Locator) => {
      const box = (await svg.boundingBox())!;
      return box.y + box.height / 2;
    };
    expect(Math.abs((await middle(icon.locator('svg'))) - (await middle(kind.locator('svg'))))).toBeLessThan(1);

    await expect(popover).toHaveCount(0);
    await icon.tap();
    await expect(popover).toHaveText('RecipeBox-2');
    await expect(popover).toHaveAccessibleName('RecipeBox-2');
    await expect(icon).toHaveAttribute('aria-expanded', 'true');
    // Under the icon, and on the screen.
    const [under, pop] = await Promise.all([icon.boundingBox(), popover.boundingBox()]);
    expect(pop!.y).toBeGreaterThan(under!.y + under!.height);
    expect(pop!.x).toBeGreaterThanOrEqual(0);
    expect(pop!.x + pop!.width).toBeLessThanOrEqual(390);
    expect(page.context().pages()).toHaveLength(1);

    await page.keyboard.press('Escape');
    await expect(popover).toHaveCount(0);
    await icon.tap();
    await expect(popover).toBeVisible();
    await icon.tap();
    await expect(popover).toHaveCount(0);
    await icon.tap();
    await expect(popover).toBeVisible();
    await kind.tap();
    await expect(popover).toHaveCount(0);
  });

  test('closed, its line has no Open, and a tap on it opens its transcript as a view', async ({
    page,
    people,
    projects,
    timeline,
    overlay,
    conversations,
    conversation,
  }) => {
    const me = await people.signIn();
    const project = await projects.make({ name: makeUnique('Phone'), members: [me.handle!] });
    const { caller } = await conversations.caller('RecipeBox-2', 'ui-sweep-triage');
    const { conversation: id } = await caller.start(project, 'How is the fix going?');
    await caller.end(id);
    await timeline.open(project);

    const line = timeline.conversation(id);
    await expect(line.root).toHaveAttribute('data-state', 'closed');
    await expect(line.root).not.toHaveClass(/\bquiet\b/);
    await expect(line.lineTitle).toHaveText('How is the fix going?');
    await expect(line.open).toHaveCount(0);
    await line.lineTime.tap();
    await expect(page).toHaveURL(conversationAddress(project, id));
    await expect(overlay.back).toBeVisible();
    await expect(conversation.title).toHaveText('Conversation');
    await expect(conversation.state).toHaveText('· Closed');
    await overlay.back.tap();
    await expect(conversation.overlay).toHaveCount(0);
  });
});
