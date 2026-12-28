/**
 * A conversation with Pilot on its project's timeline (F150.24), live: it comes in at the foot,
 * flashing, never an ask, so that the badge does not count it, its title moves with each message,
 * its Stop reaches Pilot, and closed it is its line; on a phone a tap on the line opens its
 * transcript. What its box and its line draw, where it stands on a finished project and that "N open
 * above" leaves it out are src/components/timeline/conversation-item.browser.test.tsx's, and its
 * place among step dividers, a run of work items and Pilot's jobs rows.test.ts's there.
 */

import { test, expect } from '../support/fixtures';
import { holdFlashes } from '../support/flash';
import { makeUnique } from '../support/helpers';
import { conversationAddress } from '../support/page-objects/conversation-page';

const ZONE = 'Europe/Amsterdam';
test.use({ timezoneId: ZONE });
const clock = (at: string) => new Intl.DateTimeFormat('en-GB', { hour: '2-digit', minute: '2-digit', timeZone: ZONE }).format(new Date(at));

const QUESTION = '```question id=Q1\n```\n';

// An invented line in `claude`'s shapes (backend/tests/fixtures/raw/).
const text = (id: string, words: string) =>
  JSON.stringify({
    type: 'assistant',
    message: { id: `msg_${id}`, content: [{ type: 'text', text: words }] },
    parent_tool_use_id: null,
    session_id: '5c1f8e2a-7d4b-4a93-9e06-2b8f3d7c1a64',
  });

test.describe('A conversation on the timeline', () => {
  test('comes in at the foot as a box, live, flashing, with no count in the badge; its Stop is taken, its title moves with each message, and closed it is its line', { tag: '@live' }, async ({
    page,
    people,
    projects,
    projectList,
    controller,
    chats,
    timeline,
    conversations,
    conversation,
    deploymentSse,
  }) => {
    const me = await people.signIn();
    const name = makeUnique('Box');
    const project = await projects.makeWithSession({ name, members: [me.handle!] });
    await projects.place(project, { kind: 'question', title: 'Which lake?', text: QUESTION });
    await timeline.open(project);
    await deploymentSse.ensureConnected();
    await expect(projectList.badge(name)).toHaveText('1');

    const { caller } = await conversations.caller('RecipeBox-2', 'ui-sweep-triage');
    await holdFlashes(page);
    const { conversation: id, session } = await caller.start(project, 'How is the fix going?');
    const box = timeline.conversation(id);
    await expect(box.root).toHaveClass(/\bfresh\b/);
    await expect(timeline.rows.nth(-1)).toHaveAttribute('data-conversation-id', id);
    await expect(box.root).toHaveAttribute('data-state', 'open');
    await expect(box.environment).toHaveText('RecipeBox-2');
    await expect(box.session).toHaveText('ui-sweep-triage');
    await expect(box.running).toHaveText('0m');
    await expect(box.title).toHaveText('How is the fix going?');
    // It is no ask.
    await expect(projectList.badge(name)).toHaveText('1');

    await controller.play(chats.store, session, [text('one', 'Two tests to go.')]);
    const stopped = conversation.stopped();
    await box.stop.click();
    await stopped;
    await expect(box.stop).toHaveCount(0);
    await expect(box.live).toHaveCount(0);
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
    await expect(box.lineTitle).toHaveText('And the lint?');
    const closedAt = (await projects.timeline(project)).conversations.find((each) => each.id === id)!.closed_at!;
    await expect(box.lineTime).toHaveText(clock(closedAt));
  });
});

test.describe('A conversation on a phone', () => {
  test.use({ viewport: { width: 390, height: 844 }, hasTouch: true });

  test('closed, its line has no Open, and a tap on it opens its transcript as a view', { tag: '@flow' }, async ({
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
