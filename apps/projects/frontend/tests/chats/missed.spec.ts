/**
 * What an open chat would lack in silence, since it comes by no event or came while nobody heard: a record of more than
 * 1 MiB, which Core's channel takes no event of, and comes as its number alone, and what was written while the
 * stream was broken. Each is read on from the last record that the page has, a project's chat as one of Chat's. What a view
 * gives of what it read and heard, and in which order, is src/lib/chat/live-view.test.ts's.
 */

import { apiParts } from '../support/api-routes';
import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';
import { waitForSseEvent } from '../support/helpers/test-events';
import { blockStart, delta, line, text } from '../chat/chat-tab/support';

test('A record of more than 1 MiB stands in the open chat as it is written, and what is written behind it', { tag: '@live' }, async ({ page, people, controller, chatScreen, standaloneChats }) => {
  await people.signIn();
  const env = makeUnique('env').toLowerCase();
  await controller.addEnvironment(env, 'example/Camp');
  const { chat, session } = await standaloneChats.inEnvironment(env, '/work/Camp', makeUnique('Read the map.'));
  await chatScreen.open();
  const live = chatScreen.live(chat.id);
  await chatScreen.list.row(chat.id).click();
  await live;
  const view = chatScreen.chat;
  await expect(view.messageTexts).toHaveText([chat.title]);

  const tooLarge = waitForSseEvent(page, { streamId: 'session', matcher: (event) => (event.data as { frame: string }).frame === 'too_large' });
  await controller.play(env, session, [
    line({ type: 'assistant', message: { id: 'map', role: 'assistant', content: [{ type: 'tool_use', id: 'map', name: 'Read', input: { file_path: '/work/Camp/map.txt' } }] }, parent_tool_use_id: null }),
    line({ type: 'user', message: { role: 'user', content: [{ tool_use_id: 'map', type: 'tool_result', content: 'The lake. '.repeat(120_000), is_error: false }] }, parent_tool_use_id: null }),
    text('behind', 'The lake is on it.'),
  ]);
  await tooLarge;
  await expect(view.texts).toHaveText(['The lake is on it.']);
  await view.root.getByTestId('chat.tool').first().click();
  await expect(view.root.getByText('The lake. The lake.').first()).toBeVisible();

  await controller.finish(env, session, 'success', 'The lake is on it.');
  await expect(view.replyEnds).toHaveCount(1);
});

test('What a chat wrote while the stream was broken is read on from its last record as it is back, and the reply goes on live', { tag: '@live' }, async ({
  page,
  people,
  projects,
  controller,
  timeline,
  chat,
  chats,
  hearing,
  outage,
}) => {
  const me = await people.signIn();
  const project = await projects.make({ name: makeUnique('Missed'), members: [me.handle!] });
  await timeline.open(project);
  const { chat: id, session } = await chats.start(project, 'Where do we camp?');
  await chat.live(id);
  await controller.play(chats.store, session, [text('lake', 'By the lake.'), blockStart(), delta('Or by ')]);
  await expect(chat.phantom).toHaveText('Or by');

  await outage.drop();
  await hearing.lost();
  // The text that had begun to come goes with the stream.
  await expect(chat.phantom).toHaveCount(0);
  await controller.play(chats.store, session, [delta('the river.'), text('river', 'Or by the river.')]);
  await expect(chat.texts).toHaveText(['By the lake.']);

  const reads: number[] = [];
  const records = apiParts('/api/projects/ui/sessions/*/records');
  page.on('request', (request) => {
    const { pathname, searchParams } = new URL(request.url());
    if (records(pathname) !== null) reads.push(Number(searchParams.get('after')));
  });
  const live = chat.live(id);
  await outage.end();
  await live;
  await expect(chat.texts).toHaveText(['By the lake.', 'Or by the river.']);
  expect(reads.length).toBeGreaterThan(0);
  expect(Math.min(...reads)).toBeGreaterThan(0);

  await controller.play(chats.store, session, [blockStart(), delta('Or both')]);
  await expect(chat.phantom).toHaveText('Or both');
});
