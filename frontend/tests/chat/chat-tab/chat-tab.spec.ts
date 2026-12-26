/**
 * The side panel's Chat tab (F38, F40, F44), on 008's rendering of a reply. The panel opens on it,
 * the first of its two tabs, until the person picks another (F38.1), and on it where the panel was
 * left on the Conversations tab it no longer has (F150.24). It reads the project's chats alone,
 * never a conversation with Pilot about the project, which the timeline shows. It shows the
 * project's latest chat, streamed: each person's message on the right in the primary's tint, its
 * time and avatar under it and another person's name before the time (F38.2; the chat mockup's
 * decision 13), its words Markdown as a reply's, a single line break kept and words in angle
 * brackets as typed (F186.2), an old message's quote it opens with over it and one inside it a
 * chip, each going to what it quotes (F39.3); Pilot's reply bare in the column, the server's lines
 * while the session comes up in the cue alone (F40.2), its dots dancing, its Thinking counted from
 * the press of Send, by the page's clock where the page sent the message and by the message's
 * record where it did not (C2), the phantom while a block streams (F40.4), then its time and
 * avatar, "· Stopped" by a stopped turn's and its reason in red and "· Failed" by a failed one's
 * (F44), and beside the time the copy of what Pilot said in the turn, as written (D7), on a reply
 * that said something; a date divider over each day's first message. A chat shorter than its column
 * stands at its top; at its end, a step list the reader opens grows downward, the view where it
 * stood. A chat that opens while the tab shows comes in; another person's turn streams to every
 * viewer alike.
 */

import type { Page } from '@playwright/test';
import { test, expect } from '../../support/fixtures';
import { allowClipboard, copied, expectCopied } from '../../support/clipboard';
import { coloursOf, cssColour, hue, lightness } from '../../support/contrast';
import { makeUnique } from '../../support/helpers';
import { addressOf } from '../../support/page-objects/timeline-page';
import { DrawnBar, expectDrawnBar } from '../../support/scroll-bar';
import { ZONE, clock, line, text, linkTo, saidAsMarkdown, expectMarkdown, EMPTY, LONG } from './support';

test.use({ timezoneId: ZONE });

const dayOf = (at: string) =>
  new Intl.DateTimeFormat('en-GB', { weekday: 'long', day: 'numeric', month: 'long', timeZone: ZONE }).format(new Date(at));

const blockStart = () =>
  line({ type: 'stream_event', event: { type: 'content_block_start', index: 0, content_block: { type: 'text', text: '' } }, parent_tool_use_id: null });
const delta = (words: string) =>
  line({ type: 'stream_event', event: { type: 'content_block_delta', index: 0, delta: { type: 'text_delta', text: words } }, parent_tool_use_id: null });
const toolUse = (id: string, name: string, input: object) =>
  line({ type: 'assistant', message: { id: `msg_${id}`, content: [{ type: 'tool_use', id, name, input }] }, parent_tool_use_id: null });
const toolResult = (id: string, content: string) =>
  line({ type: 'user', message: { role: 'user', content: [{ tool_use_id: id, type: 'tool_result', content }] }, parent_tool_use_id: null });
const thinkingStart = () =>
  line({ type: 'stream_event', event: { type: 'content_block_start', index: 0, content_block: { type: 'thinking', thinking: '' } }, parent_tool_use_id: null });

const MINUTE = 60_000;

/** A span as the cue words it (`duration()` in src/lib/chat/format.ts): "4 s", "1 min 5 s". */
function duration(ms: number): string {
  const s = Math.max(0, Math.round(ms / 1000));
  if (s < 60) return `${s} s`;
  const m = Math.floor(s / 60);
  return s % 60 ? `${m} min ${s % 60} s` : `${m} min`;
}

/** The cue's words at `at`, for a press of Send between `from` and `to`, all by the page's clock. */
function thinkingSince(from: number, to: number, at: number): RegExp {
  const words = new Set<string>();
  for (let press = from; press < to; press += 100) words.add(duration(at - press));
  words.add(duration(at - to));
  return new RegExp(`^Thinking · (${[...words].join('|')})$`);
}

/** The page's clock, read in the page. */
// eslint-disable-next-line no-restricted-properties -- The page's own clock, read to set it, pause it and count from it.
const pageNow = (page: Page) => page.evaluate(() => Date.now());

/** The page comes back into view: the cue counts again at once. */
const cameIntoView = (page: Page) => page.evaluate(() => document.dispatchEvent(new Event('visibilitychange')));

test.describe('The Chat tab', () => {
  test('is the panel’s first tab and the one it opens on, says what to ask while the project has no chat, and stays the tab the person picked, kept in the browser', async ({
    page,
    people,
    projects,
    timeline,
    panel,
    chat,
  }) => {
    const me = await people.signIn();
    const project = await projects.make({ name: makeUnique('Tabs'), members: [me.handle!] });
    const read = chat.read();
    await timeline.open(project);
    await read;

    await expect(panel.head.getByRole('tab')).toHaveText(['Chat', 'Documents']);
    await expect(chat.tab).toHaveAttribute('aria-selected', 'true');
    await expect(panel.documentsTab).toHaveAttribute('aria-selected', 'false');
    await expect(chat.empty).toHaveText(EMPTY);
    await expect(chat.failed).toHaveCount(0);

    await panel.documentsTab.click();
    await expect(chat.root).toHaveCount(0);
    await expect(panel.projectDocument.root).toBeVisible();
    const kept = () => page.evaluate(() => (JSON.parse(localStorage.getItem('pilot')!) as { panels: Record<string, unknown> }).panels);
    expect((await kept())[project]).toEqual({ tab: 'documents' });

    await timeline.open(project);
    await expect(panel.documentsTab).toHaveAttribute('aria-selected', 'true');
    await chat.tab.click();
    await expect(chat.empty).toHaveText(EMPTY);
    expect((await kept())[project]).toEqual({ tab: 'chat' });
  });

  test('reads the project’s chats alone: a conversation with Pilot about the project, which the timeline shows, adds no tab, and the Chat tab shows no chat, takes a message, offers no Stop while Pilot answers it and carries no dot for its reply; a panel left on the Conversations tab opens on Chat', async ({
    page,
    people,
    projects,
    controller,
    timeline,
    panel,
    chat,
    chats,
    conversations,
  }) => {
    const me = await people.signIn();
    const project = await projects.make({ name: makeUnique('Talk'), members: [me.handle!] });
    const { caller } = await conversations.caller('RecipeBox-2', 'ui-sweep-triage');
    const { conversation, session } = await caller.start(project, 'How is the fix going?');
    await timeline.open(project);
    // The panel left on the Conversations tab, which it no longer has.
    await page.evaluate((id) => {
      const saved = JSON.parse(localStorage.getItem('pilot') ?? '{}') as { panels?: Record<string, unknown> };
      localStorage.setItem('pilot', JSON.stringify({ ...saved, panels: { ...saved.panels, [id]: { tab: 'conversations' } } }));
    }, project);
    const read = chat.read();
    await timeline.open(project);
    await read;

    await expect(timeline.conversation(conversation).root).toBeVisible();
    await expect(panel.head.getByRole('tab')).toHaveText(['Chat', 'Documents']);
    await expect(chat.tab).toHaveAttribute('aria-selected', 'true');
    await expect(chat.empty).toHaveText(EMPTY);
    await expect(chat.messages).toHaveCount(0);
    await expect(chat.stop).toHaveCount(0);
    await expect(chat.send).toBeVisible();
    expect((await chats.list(project)).chats).toEqual([]);

    // Pilot's reply in the conversation leaves no dot.
    await controller.play(chats.store, session, [text('one', 'Two tests to go.')]);
    await controller.finish(chats.store, session, 'success', 'Two tests to go.');
    await conversations.idle(project, conversation);
    await timeline.refocus();
    await expect(timeline.conversation(conversation).stop).toHaveCount(0);
    await expect(chat.tabDot).toHaveCount(0);
    await expect(panel.head.getByRole('tab')).toHaveText(['Chat', 'Documents']);
    expect((await chats.list(project)).unread).toBe(false);
  });

  test('streams a chat that opens while it shows: the person’s message on the right under the day, the server’s lines in the cue alone, the phantom, then the reply bare in the column over its time and Pilot’s avatar', { tag: '@core' }, async ({
    people,
    projects,
    controller,
    timeline,
    chat,
    chats,
  }) => {
    const me = await people.signIn({ name: 'Ada Example' });
    const project = await projects.make({ name: makeUnique('Chat'), members: [me.handle!] });
    const read = chat.read();
    await timeline.open(project);
    await read;
    await expect(chat.empty).toBeVisible();

    const { chat: id, session } = await chats.start(project, 'Which tent do we take?');
    await expect(chat.messageTexts).toHaveText(['Which tent do we take?']);
    await expect(chat.empty).toHaveCount(0);
    const sent = (await projects.records(id)).records.find((record) => record.kind === 'send')!;
    await expect(chat.days).toHaveText([dayOf(sent.at)]);
    // Their own message carries no name: its time, and their avatar.
    await expect(chat.names).toHaveCount(0);
    await expect(chat.messageEnds.locator('time')).toHaveText([clock(sent.at)]);
    await expect(chat.messageEnds.locator('.avatar')).toHaveAttribute('title', 'Ada Example');
    // The server's lines while the session comes up show in the cue, and nowhere else.
    await expect(chat.cue).toHaveText('Creating the session');
    await expect(chat.texts).toHaveCount(0);
    await expect(chat.replyEnds).toHaveCount(0);

    await controller.play(chats.store, session, [blockStart(), delta('The dome ')]);
    await expect(chat.phantom).toHaveText('The dome');
    await expect(chat.cue).toHaveText('Writing');
    await controller.play(chats.store, session, [delta('is lighter.'), text('one', 'The dome is lighter.')]);
    await expect(chat.phantom).toHaveCount(0);
    await expect(chat.texts).toHaveText(['The dome is lighter.']);
    await controller.finish(chats.store, session, 'success', 'The dome is lighter.');
    // The end line stands before the records are read: read straight after the finish, the last
    // record may be the one before the turn's end, a minute earlier when the finish crosses one.
    await expect(chat.replyEnds).toHaveCount(1);
    const { records } = await projects.records(id);
    await expect(chat.replyEnds).toHaveText([clock(records.at(-1)!.at)]);
    await expect(chat.replyEnds.locator('.avatar')).toHaveAttribute('title', 'Pilot');
    await expect(chat.cue).toHaveCount(0);

    // The message on the right, at least 9 % of the column free on its left; the reply from its left.
    const [column, message, reply] = await Promise.all([chat.body, chat.messageTexts.first(), chat.texts.first()].map(async (each) => (await each.boundingBox())!));
    expect(message.x).toBeGreaterThan(column.x + column.width * 0.09);
    expect(message.x + message.width).toBeGreaterThan(column.x + column.width - 32);
    expect(reply.x).toBeLessThan(column.x + 32);
  });

  for (const theme of ['light', 'dark'] as const) {
    test(`draws a person’s words as the opening prompt is drawn, unframed, on the primary’s tint a step ${theme === 'light' ? 'darker' : 'lighter'}, the tail at the foot; Pilot’s mark in the primary blue, ${theme}`, async ({
      page,
      people,
      projects,
      controller,
      timeline,
      chat,
      chats,
    }) => {
      await page.emulateMedia({ colorScheme: theme });
      const me = await people.signIn();
      const project = await projects.make({ name: makeUnique('Bubbles'), members: [me.handle!], opening: 'Let us plan the summer trip.' });
      await timeline.open(project);
      await expect(page.locator('html')).toHaveAttribute('data-theme', theme);
      const { session } = await chats.start(project, 'Which tent do we take?');
      await controller.play(chats.store, session, [text('one', 'The dome is lighter.')]);
      await controller.finish(chats.store, session, 'success', 'The dome is lighter.');
      await expect(chat.replyEnds).toHaveCount(1);

      const message = chat.messageTexts.first();
      const prompt = timeline.opening.locator('.bubble');
      await expect(message).toHaveCSS('border-top-width', '0px');
      for (const [corner, radius] of [
        ['top-left', '14px'],
        ['top-right', '14px'],
        ['bottom-right', '4px'],
        ['bottom-left', '14px'],
      ]) {
        await expect(message).toHaveCSS(`border-${corner}-radius`, radius);
      }
      await expect(prompt).toHaveCSS('background-color', await cssColour(page, 'hsl(var(--primary-muted))'));
      const [mine, opening] = await Promise.all([coloursOf(message), coloursOf(prompt)]);
      expect(Math.abs(hue(mine.background) - hue(opening.background))).toBeLessThan(4);
      if (theme === 'light') expect(lightness(mine.background)).toBeLessThan(lightness(opening.background));
      else expect(lightness(mine.background)).toBeGreaterThan(lightness(opening.background));

      // Pilot's mark under the reply: its lines the primary blue, the light theme's in its strong
      // shade (D179), its circle grey.
      const mark = chat.replyEnds.locator('.avatar.pilot');
      const blue = await cssColour(page, theme === 'light' ? 'hsl(var(--primary-strong))' : 'hsl(var(--primary))');
      await expect(mark).toHaveCSS('color', blue);
      await expect(mark.locator('path').first()).toHaveCSS('stroke', blue);
      await expect(mark).toHaveCSS('background-color', await cssColour(page, 'hsl(var(--avatar-pilot))'));
    });
  }

  test('stands at the top of its column while it is shorter than that', async ({ people, projects, timeline, chat, chats }) => {
    const me = await people.signIn();
    const project = await projects.make({ name: makeUnique('Short chat'), members: [me.handle!] });
    await timeline.open(project);
    await chats.start(project, 'Which tent do we take?');
    await expect(chat.messageTexts).toHaveText(['Which tent do we take?']);

    const [body, first, message] = await Promise.all([chat.body, chat.days.first(), chat.messageTexts.first()].map(async (each) => (await each.boundingBox())!));
    expect(first.y - body.y).toBeLessThan(24);
    expect(message.y + message.height).toBeLessThan(body.y + body.height / 2);
  });

  test('at its end, opens a step list downward: the list’s line and the view stay where they stood, and the end is let go', async ({
    people,
    projects,
    controller,
    timeline,
    chat,
    chats,
  }) => {
    const me = await people.signIn();
    const project = await projects.make({ name: makeUnique('Steps'), members: [me.handle!] });
    await timeline.open(project);
    const { session } = await chats.start(project, 'Which route do we take?');
    const reads = ['a', 'b', 'c'].flatMap((name) => [
      toolUse(`read_${name}`, 'Read', { file_path: `/work/Example/${name}.md` }),
      toolResult(`read_${name}`, `Stage ${name}.`),
    ]);
    await controller.play(chats.store, session, [text('route', LONG), ...reads, text('end', 'The lake route it is.')]);
    await controller.finish(chats.store, session, 'success', 'The lake route it is.');
    const run = chat.root.getByTestId('chat.run');
    await expect(chat.replyEnds).toHaveCount(1);
    // The line's running words are held a moment (C1): what the run did stands before the view is measured.
    await expect(run.getByRole('button', { expanded: false })).toHaveText('Read 3 files · 3 steps');
    await expect(run).toBeInViewport();
    const fromBottom = () => chat.body.evaluate((body) => body.scrollHeight - body.scrollTop - body.clientHeight);
    await expect.poll(fromBottom).toBeLessThanOrEqual(1);
    const scrollTop = () => chat.body.evaluate((body) => body.scrollTop);
    const top = await scrollTop();
    const before = (await run.boundingBox())!;

    const letGo = chat.sticky(false);
    await run.getByRole('button', { expanded: false }).click();
    await letGo;
    await expect(run.getByRole('button', { expanded: true })).toBeVisible();
    expect(await scrollTop()).toBe(top);
    expect(Math.abs((await run.boundingBox())!.y - before.y)).toBeLessThan(1);
    expect(await fromBottom()).toBeGreaterThan(32);
  });

  test('lets go of its end on a drag of its drawn bar and under the wheel over the bar, what streams in after growing under the view; the bar runs down to the composer', async ({
    page,
    people,
    projects,
    controller,
    timeline,
    chat,
    chats,
  }) => {
    const me = await people.signIn();
    const project = await projects.make({ name: makeUnique('Bar'), members: [me.handle!] });
    await timeline.open(project);
    const { session } = await chats.start(project, 'Which route do we take?');
    await controller.play(chats.store, session, [text('route', LONG)]);
    await expect(chat.texts).toHaveCount(1);
    const fromBottom = () => chat.body.evaluate((body) => body.scrollHeight - body.scrollTop - body.clientHeight);
    await expect.poll(fromBottom).toBeLessThanOrEqual(1);
    const bar = new DrawnBar(page, chat.body, 'chat.scrollbar');
    await expectDrawnBar(chat.body);
    const [track, composer] = await Promise.all([bar.root.boundingBox(), chat.composer.boundingBox()]);
    expect(track!.y + track!.height).toBeCloseTo(composer!.y, 0);

    await chat.body.hover();
    const dragged = chat.sticky(false);
    await bar.drag(page, -80);
    await dragged;
    await controller.play(chats.store, session, [text('back', LONG)]);
    await expect(chat.texts).toHaveCount(2);
    await expect.poll(fromBottom).toBeGreaterThan(300);

    const stuck = chat.sticky(true);
    await chat.body.hover();
    await page.mouse.wheel(0, 100_000);
    await stuck;
    const { bar: box } = await bar.geometry();
    await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
    const wheeled = chat.sticky(false);
    await page.mouse.wheel(0, -300);
    await wheeled;
    await controller.play(chats.store, session, [text('lake', LONG)]);
    await expect(chat.texts).toHaveCount(3);
    await expect.poll(fromBottom).toBeGreaterThan(300);
  });

  test('a step list the reader opened at its end and closed again leaves the view at its end, following the reply streaming on', async ({
    people,
    projects,
    controller,
    timeline,
    chat,
    chats,
  }) => {
    const me = await people.signIn();
    const project = await projects.make({ name: makeUnique('Steps closed'), members: [me.handle!] });
    await timeline.open(project);
    const { session } = await chats.start(project, 'Which route do we take?');
    const reads = ['a', 'b', 'c'].flatMap((name) => [
      toolUse(`read_${name}`, 'Read', { file_path: `/work/Example/${name}.md` }),
      toolResult(`read_${name}`, `Stage ${name}.`),
    ]);
    await controller.play(chats.store, session, [text('route', LONG), ...reads]);
    const run = chat.root.getByTestId('chat.run');
    // The line's running words are held a moment (C1): what the run did stands before the click.
    await expect(run.getByRole('button', { expanded: false })).toHaveText('Read 3 files · 3 steps');
    await expect(run).toBeInViewport();
    const fromBottom = () => chat.body.evaluate((body) => body.scrollHeight - body.scrollTop - body.clientHeight);
    await expect.poll(fromBottom).toBeLessThanOrEqual(1);

    const letGo = chat.sticky(false);
    await run.getByRole('button', { expanded: false }).click();
    await letGo;
    const takenBack = chat.sticky(true);
    await run.getByRole('button', { expanded: true }).click();
    await expect(run.getByRole('button', { expanded: false })).toBeVisible();
    await takenBack;
    expect(await fromBottom()).toBeLessThanOrEqual(1);

    const lines = Array.from({ length: 12 }, (_, index) => `${index + 1}. Camp ${index + 1}, by the river.`).join('\n');
    await controller.play(chats.store, session, [text('camps', lines)]);
    await expect(chat.texts.last()).toContainText('Camp 12, by the river.');
    await expect.poll(fromBottom).toBeLessThanOrEqual(1);
  });

  test('shows another person’s message with their name before its time and their avatar, and streams their turn to the viewer as to them', async ({
    people,
    projects,
    controller,
    timeline,
    chat,
    chats,
  }) => {
    const me = await people.signIn({ name: 'Ada Example' });
    const bea = await chats.other('Bea Example', makeUnique('bea', 8));
    const project = await projects.make({ name: makeUnique('Watched'), members: [me.handle!, bea.handle] });
    const read = chat.read();
    await timeline.open(project);
    await read;

    const { chat: id, session } = await chats.start(project, 'Can we go in May?', bea);
    await expect(chat.messageTexts).toHaveText(['Can we go in May?']);
    await expect(chat.names).toHaveText(['Bea Example']);
    await expect(chat.messageEnds.locator('.avatar')).toHaveAttribute('title', 'Bea Example');
    const live = chat.live(id);
    await expect(chat.cue).toHaveText('Creating the session');
    await live;
    await controller.play(chats.store, session, [blockStart(), delta('May works ')]);
    await expect(chat.phantom).toHaveText('May works');
    await controller.play(chats.store, session, [delta('for both of you.'), text('may', 'May works for both of you.')]);
    await expect(chat.texts).toHaveText(['May works for both of you.']);
    await controller.finish(chats.store, session, 'success', 'May works for both of you.');
    await expect(chat.replyEnds).toHaveCount(1);

    // The viewer's own message in the same chat: no name, and the two in their order.
    await chats.send(project, 'Then May it is.');
    await expect(chat.messageTexts).toHaveText(['Can we go in May?', 'Then May it is.']);
    await expect(chat.names).toHaveText(['Bea Example']);
    await chats.working(session);
    await controller.play(chats.store, session, [text('noted', 'Noted.')]);
    await controller.finish(chats.store, session, 'success', 'Noted.');
    await expect(chat.texts).toHaveText(['May works for both of you.', 'Noted.']);
    await expect(chat.replyEnds).toHaveCount(2);
    await expect(chat.days).toHaveCount(1);
  });

  test('shows an old message’s quote it opens with over it and one inside it as a chip, each going to what it quotes; the words as Markdown, a tag naming no quote as typed', async ({
    page,
    people,
    projects,
    timeline,
    chat,
    chats,
  }) => {
    const me = await people.signIn();
    const project = await projects.makeWithSession({ name: makeUnique('Quoted'), members: [me.handle!] });
    const packing = await projects.place(project, {
      kind: 'document',
      title: 'Packing',
      text: '## Which tent?\n\n```decision id=D1\noptions:\n  - Dome\n  - Tunnel\n```\n',
    });
    const words = [
      `<quoted_item id="${packing}">Packing</quoted_item id="${packing}">`,
      'Is *this* still open, or settled in',
      `<quoted_block id="${packing}/D1">Which tent?</quoted_block id="${packing}/D1">?`,
      '<quoted_path path="notes.md">Notes</quoted_path path="notes.md">',
    ].join(' ');
    await chats.start(project, words);
    await timeline.open(project);

    await expect(chat.quotes).toHaveText(['Packing', 'Which tent?']);
    await expect(chat.quotes.first()).toHaveAttribute('data-quote', `item ${packing}`);
    await expect(chat.messageTexts).toHaveText(
      'Is this still open, or settled in Which tent?? <quoted_path path="notes.md">Notes</quoted_path path="notes.md">',
    );
    await expect(chat.messageTexts.locator('em')).toHaveText('this');
    const [line, text] = await Promise.all([chat.quotes.first().boundingBox(), chat.messageTexts.boundingBox()]);
    expect(line!.y + line!.height).toBeLessThanOrEqual(text!.y);
    await expect(chat.messageTexts.getByTestId('chat.quote')).toHaveText(['Which tent?']);

    await chat.messageTexts.getByTestId('chat.quote').click();
    await expect(page).toHaveURL(await projects.linkAt(addressOf(project, packing, 'D1')));
    await chat.quotes.first().click();
    await expect(page).toHaveURL(await projects.linkAt(addressOf(project, packing)));
  });

  test('draws a person’s words as Markdown, as a reply’s: a single line break kept, words in angle brackets as typed, ticket ids and repos linked and any other link underlined, a link of Pilot’s own the thing’s icon and name', async ({
    backendUrl,
    links,
    people,
    projects,
    timeline,
    chat,
    chats,
  }) => {
    await links.set({ ticket_url_template: `${backendUrl}/tickets/{id}` });
    const me = await people.signIn();
    const project = await projects.makeWithSession({ name: makeUnique('Said'), members: [me.handle!] });
    const tent = await projects.place(project, { kind: 'notice', title: 'Which tent we take', text: 'A notice.\n' });
    const { seq } = await projects.item(project, tent);
    await chats.start(project, saidAsMarkdown(linkTo(project, `items/${seq}`)));
    await timeline.open(project);

    await expectMarkdown(chat.messageTexts.first(), backendUrl);
  });

  test('shows a stopped turn as it streamed, its half-written block gone, with “· Stopped” by its time; a failed one its reason in red and “· Failed”', async ({
    people,
    projects,
    controller,
    timeline,
    chat,
    chats,
  }) => {
    const me = await people.signIn();
    const project = await projects.make({ name: makeUnique('Stopped'), members: [me.handle!] });
    await timeline.open(project);
    const { chat: id, session } = await chats.start(project, 'Survey the campsites.');
    const live = chat.live(id);
    await expect(chat.cue).toHaveText('Creating the session');
    await live;

    await controller.play(chats.store, session, [text('first', 'Three sites so far.'), blockStart(), delta('The fourth ')]);
    await expect(chat.phantom).toHaveText('The fourth');
    await chats.stop(project);
    await expect(chat.phantom).toHaveCount(0);
    await expect(chat.texts).toHaveText(['Three sites so far.']);
    const stopped = (await projects.records(id)).records.at(-1)!;
    await expect(chat.replyEnds).toHaveText([`${clock(stopped.at)}· Stopped`]);

    await chats.send(project, 'Carry on.');
    await chats.working(session);
    await controller.finish(chats.store, session, 'error', 'The model is overloaded.');
    await expect(chat.failures).toHaveText(['The model is overloaded.']);
    await expect(chat.failures.locator('[class*="text-destructive"]')).toHaveCount(1);
    const failed = (await projects.records(id)).records.at(-1)!;
    await expect(chat.replyEnds.last()).toHaveText(`${clock(failed.at)}· Failed`);
    await expect(chat.replyEnds.last().getByText('· Failed')).toHaveClass(/text-destructive-text/);
  });

  test('an ended reply has its copy beside its time, in the row’s own height: what Pilot said in it as written, its texts a blank line apart, a check showing for a moment; a running reply has none, nor one that said nothing', async ({
    context,
    page,
    people,
    projects,
    controller,
    timeline,
    chat,
    chats,
  }) => {
    await allowClipboard(context);
    const me = await people.signIn();
    const project = await projects.make({ name: makeUnique('Said'), members: [me.handle!] });
    await timeline.open(project);
    const { session } = await chats.start(project, 'Which tent do we take?');
    const first = 'The **dome** is lighter:\n\n- 2 kg\n- one pole';
    const second = 'Take `the dome`.';
    await controller.play(chats.store, session, [
      text('one', first),
      toolUse('read', 'Read', { file_path: '/work/Example/tents.md' }),
      toolResult('read', '# Tents'),
      text('two', second),
    ]);
    await expect(chat.texts).toHaveCount(2);
    await expect(chat.replyCopies).toHaveCount(0);

    await controller.finish(chats.store, session, 'success', 'Take the dome.');
    await expect(chat.replyCopies).toHaveCount(1);
    const copy = chat.replyCopies.first();
    await expect(copy).toHaveAttribute('title', 'Copy the reply');
    const [time, at] = await Promise.all([chat.replyEnds.locator('time'), copy].map(async (each) => (await each.boundingBox())!));
    expect(at.x).toBeGreaterThanOrEqual(time.x + time.width);
    expect(at.y + at.height / 2).toBeCloseTo(time.y + time.height / 2, 0);

    await copy.click();
    await expectCopied(page, copy, 'Reply copied');
    expect(await copied(page)).toBe(`${first}\n\n${second}`);
    await expect(copy).toHaveAttribute('data-copy-state', 'idle');

    await chats.send(project, 'Check the pegs.');
    await chats.working(session);
    await controller.play(chats.store, session, [toolUse('pegs', 'Read', { file_path: '/work/Example/pegs.md' }), toolResult('pegs', '# Pegs')]);
    await controller.finish(chats.store, session, 'success', '');
    await expect(chat.replyEnds).toHaveCount(2);
    await expect(chat.replyCopies).toHaveCount(1);
    const [said, silent] = await Promise.all([chat.replyEnds.first(), chat.replyEnds.last()].map(async (each) => (await each.boundingBox())!));
    expect(said.height).toBe(silent.height);
  });

  test('a reply’s copy gives each link of Pilot’s own in it as the full one, its thing’s current link, and any other link as written', async ({
    context,
    page,
    people,
    projects,
    controller,
    timeline,
    chat,
    chats,
  }) => {
    await allowClipboard(context);
    const me = await people.signIn();
    const project = await projects.makeWithSession({ name: makeUnique('Full'), members: [me.handle!] });
    const decision = await projects.place(project, { kind: 'decision', title: 'Which tent?', text: 'Which one?\n\n```decision id=D1\noptions:\n  - Dome\n  - Tunnel\n```\n' });
    const { link } = await projects.item(project, decision);
    // The brain's short link: the ids alone.
    const short = link.replace(/-[^/]*$/, '');
    expect(short).toMatch(/\/items\/\d+$/);
    await timeline.open(project);
    const { session } = await chats.start(project, 'Which tent do we take?');
    const reply = `Answer [the tent](${short}) first, then ${short}. See https://example.com/tents.`;
    await controller.play(chats.store, session, [text('one', reply)]);
    await controller.finish(chats.store, session, 'success', reply);
    await expect(chat.texts.getByTestId('reference')).toHaveCount(2);
    await expect(chat.texts.getByTestId('reference').last()).toHaveText('Which tent?');

    await chat.replyCopies.first().click();
    await expectCopied(page, chat.replyCopies.first(), 'Reply copied');
    expect(await copied(page)).toBe(`Answer [the tent](${link}) first, then ${link}. See https://example.com/tents.`);
  });

  test('counts Thinking from the press of Send, by this page’s clock where this page sent the message and by the message’s record where it did not, never again from a later block; its dots dancing, “Waiting for Pilot” among them', async ({
    page,
    people,
    projects,
    controller,
    timeline,
    chat,
    chats,
  }) => {
    const me = await people.signIn();
    const project = await projects.make({ name: makeUnique('Thinking'), members: [me.handle!] });
    await page.clock.install();
    await timeline.open(project);
    // This page's clock an hour ahead of the server's: counted from its record, a press would read an hour.
    await page.clock.setSystemTime((await pageNow(page)) + 60 * MINUTE);
    const opened = await chats.opening(project);
    await chat.field.fill('Which tent do we take?');
    const sent = chat.acted('send');
    const before = await pageNow(page);
    await chat.send.click();
    const after = await pageNow(page);
    await sent;
    const session = await opened();
    const { id } = (await chats.list(project)).chats.at(-1)!;
    await chat.live(id);
    await expect(chat.dots).toBeVisible();

    // The page's clock stands still from here; the cue counts again once the page comes back into view.
    await page.clock.pauseAt((await pageNow(page)) + 1_000);
    const paused = await pageNow(page);
    await controller.play(chats.store, session, [thinkingStart()]);
    await expect(chat.cue).toHaveText(/^Thinking · /);
    await cameIntoView(page);
    await expect(chat.cue).toHaveText(thinkingSince(before, after, paused));
    // A later thinking block counts from the press still. The wall clock alone moves, the cue's: the
    // stream's silence watch reads the monotonic clock, and a jump of two heartbeats there opens the
    // stream again, losing the partials played before the Session's subscription stands again.
    await page.clock.setSystemTime(paused + 10_000);
    await controller.play(chats.store, session, [text('weigh', 'Weighing them.'), thinkingStart()]);
    await expect(chat.texts).toHaveText(['Weighing them.']);
    await expect(chat.cue).toHaveText(/^Thinking · /);
    await cameIntoView(page);
    await expect(chat.cue).toHaveText(thinkingSince(before, after, paused + 10_000));
    await controller.play(chats.store, session, [text('dome', 'The dome.')]);
    await controller.finish(chats.store, session, 'success', 'The dome.');
    await expect(chat.replyEnds).toHaveCount(1);

    // A message this page did not send, as after a reload: from its record.
    await page.clock.resume();
    await chats.send(project, 'And the stove?');
    await chats.working(session);
    await expect(chat.cue).toHaveText('Waiting for Pilot');
    await expect(chat.dots).toBeVisible();
    await page.clock.pauseAt((await pageNow(page)) + 1_000);
    await controller.play(chats.store, session, [thinkingStart()]);
    await expect(chat.cue).toHaveText(/^Thinking · /);
    const message = (await projects.records(id)).records.filter((record) => record.kind === 'send').at(-1)!;
    await page.clock.setSystemTime(Date.parse(message.at) + 5 * MINUTE);
    await cameIntoView(page);
    await expect(chat.cue).toHaveText('Thinking · 5 min');
    await controller.finish(chats.store, session, 'success', 'The gas one.');
  });

  test('Archive closes the chat open then, its “Chat closed · <time>” coming while the tab shows', async ({ people, projects, controller, timeline, chat, chats }) => {
    const me = await people.signIn();
    const project = await projects.make({ name: makeUnique('Archived'), members: [me.handle!] });
    await timeline.open(project);
    const { session } = await chats.start(project, 'Wrap it up.');
    await controller.play(chats.store, session, [text('done', 'All wrapped up.')]);
    await controller.finish(chats.store, session, 'success', 'All wrapped up.');
    await expect(chat.replyEnds).toHaveCount(1);
    await expect(chat.closed).toHaveCount(0);

    await projects.transition(project, 'archived');
    const [closed] = (await chats.list(project)).chats;
    expect(closed!.close_cause).toBe('archived');
    await expect(chat.closed).toHaveText(`Chat closed · ${clock(closed!.closed_at!)}`);
    await expect(chat.texts).toHaveText(['All wrapped up.']);
  });
});
