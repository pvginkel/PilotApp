/**
 * The side panel's Chat tab (F38, F40, F44, F130.1), on 008's rendering of a reply. The panel opens
 * on it, the first of its two tabs, until the person picks another (F38.1), and on it where the
 * panel was left on the Conversations tab it no longer has (F150.24). It reads the project's chats
 * alone, never a conversation with Pilot about the project, which the timeline shows. It shows the project's
 * latest chat, streamed: each person's message on the right in the primary's tint, its time and
 * avatar under it and another person's name before the time (F38.2; the chat mockup's decision 13),
 * its words Markdown as a reply's, a single line break kept and words in angle brackets as typed
 * (F186.2), an old message's quote it opens with over it and one inside it a chip, each going to
 * what it quotes (F39.3);
 * Pilot's reply bare in the column, the server's lines while the session comes up in the cue alone
 * (F40.2), its dots dancing, its Thinking counted from the press of Send, by the page's clock where
 * the page sent the message and by the message's record where it did not (C2), the phantom while a block streams (F40.4), then its time and avatar, "· Stopped" by a
 * stopped turn's and its reason in red and "· Failed" by a failed one's (F44), and beside the time the copy of what Pilot said
 * in the turn, as written (D7), on a reply that said something; a date divider over
 * each day's first message. A chat shorter than its column stands at its top; at its end, a step
 * list the reader opens grows downward, the view where it stood. A chat that opens while the tab
 * shows comes in; another person's turn streams to every viewer alike. With no chat open the latest closed one shows above "Chat closed ·
 * <time>", and the next message starts a new chat below it; "Load previous" at the top loads the
 * chat before above what is in view and leaves the view where it is (F130.1, C10). How far back it
 * shows is kept in the page, by the project, back from another project or tab, and a reload starts
 * from the latest (C9); a chat opened since it last showed has it show the latest alone, the list
 * the page last read included (C11). Nothing stands in
 * it while its read is under way, and "The chat did not load." where it fails (F113). On a phone it
 * is the same column, the composer over its foot (F98.3; the composer's own specs: composer.spec.ts).
 */

import type { Locator, Page, Request } from '@playwright/test';
import type { components } from '@/lib/api/generated/types';
import { test, expect } from '../support/fixtures';
import { allowClipboard, copied, expectCopied } from '../support/clipboard';
import { coloursOf, cssColour, hue, lightness } from '../support/contrast';
import { expectConsoleError, makeUnique } from '../support/helpers';
import type { Chats } from '../support/chats';
import type { Controller } from '../support/controller';
import { slowNetwork } from '../support/network';
import { addressOf } from '../support/page-objects/timeline-page';
import { DrawnBar, expectDrawnBar } from '../support/scroll-bar';
import { projectAddress, type Projects } from '../support/projects';

const ZONE = 'Europe/Amsterdam';
test.use({ timezoneId: ZONE });
const clock = (at: string) => new Intl.DateTimeFormat('en-GB', { hour: '2-digit', minute: '2-digit', timeZone: ZONE }).format(new Date(at));
const dayOf = (at: string) =>
  new Intl.DateTimeFormat('en-GB', { weekday: 'long', day: 'numeric', month: 'long', timeZone: ZONE }).format(new Date(at));

// Invented lines in `claude`'s shapes (backend/tests/fixtures/raw/), each naming its conversation.
const CONVERSATION = '9b2e4c71-3a5d-4f8e-b6c0-2d7a1e5f9c38';
const line = (value: object) => JSON.stringify({ ...value, session_id: CONVERSATION });
const text = (id: string, words: string) =>
  line({ type: 'assistant', message: { id: `msg_${id}`, content: [{ type: 'text', text: words }] }, parent_tool_use_id: null });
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

type ProjectList = components['schemas']['ProjectListResponseSchema.e86ccd6'];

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

/** The link of the project `id`'s thing at `path`, on the page's origin, as text writes it. */
const linkTo = (id: string, path: string) => `${new URL(process.env.FRONTEND_URL!).origin}${projectAddress(id)}/${path}`;

/** A person's message in Markdown: emphasis, a line break, a list, code, words in angle brackets, a block of them, links. */
const saidAsMarkdown = (link: string) =>
  [
    'The **dome** or the tunnel?',
    'Which is lighter:',
    '',
    '- the dome, P-12',
    '- the tunnel, from pvginkel/Example',
    '',
    `Run \`pilot.py plan task add\` with <task id>, as [the guide](https://example.com/guide) says, then ${link}.`,
    '',
    '<branch>',
    'on a line of its own',
  ].join('\n');

/** `message` draws `saidAsMarkdown()`'s words as Markdown. */
async function expectMarkdown(message: Locator, backendUrl: string) {
  const paragraphs = message.locator('p');
  await expect(message.locator('strong')).toHaveText('dome');
  // A single line break stays a line break, where Markdown would join the two lines.
  await expect(paragraphs.first().locator('br')).toHaveCount(1);
  expect(await paragraphs.first().evaluate((each) => (each as HTMLElement).innerText)).toBe('The dome or the tunnel?\nWhich is lighter:');
  await expect(message.locator('li')).toHaveText(['the dome, P-12', 'the tunnel, from pvginkel/Example']);
  await expect(message.locator('code')).toHaveText('pilot.py plan task add');
  // Words in angle brackets as typed, a line of them too, its line break kept.
  await expect(paragraphs.nth(1)).toContainText('with <task id>, as the guide says, then Which tent we take.');
  expect(await paragraphs.nth(2).evaluate((each) => (each as HTMLElement).innerText)).toBe('<branch>\non a line of its own');

  // F93's links, and any other, underlined on the bubble; a ticket id and a repo open in a new tab.
  const ticket = message.getByRole('link', { name: 'P-12' });
  await expect(ticket).toHaveAttribute('href', `${backendUrl}/tickets/P-12`);
  await expect(message.getByRole('link', { name: 'pvginkel/Example' })).toHaveAttribute('href', 'https://github.com/pvginkel/Example');
  const guide = message.getByRole('link', { name: 'the guide' });
  await expect(guide).toHaveAttribute('target', '_blank');
  for (const each of [ticket, guide]) await expect(each).toHaveCSS('text-decoration-line', 'underline');

  // A link of Pilot's own is the thing's name, its icon before it, in the link colour and not underlined.
  const reference = message.getByTestId('reference');
  await expect(reference).toHaveText('Which tent we take');
  await expect(reference).toHaveClass(/\bref\b/);
  await expect(reference.locator('.ref-lead svg.ref-icon')).toHaveCount(1);
  await expect(reference).toHaveCSS('text-decoration-line', 'none');
}

const EMPTY = 'Ask Pilot about this project: how a session is going, what an item means, a change to the plan. Discuss on an item quotes it here.';

// A reply long enough to fill the tab's view.
const LONG = ['The route, stage by stage:', '', ...Array.from({ length: 30 }, (_, index) => `${index + 1}. Stage ${index + 1}, by the lake.`)].join('\n');
const TENT = ['The dome, pitch by pitch:', '', ...Array.from({ length: 30 }, (_, index) => `${index + 1}. Pitch ${index + 1}, by the lake.`)].join('\n');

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

  test('streams a chat that opens while it shows: the person’s message on the right under the day, the server’s lines in the cue alone, the phantom, then the reply bare in the column over its time and Pilot’s avatar', async ({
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

  test('shows a closed chat above “Chat closed · <time>” and the next message’s chat below it; opened again, the latest alone, “Load previous” loading the chat before above what is in view and leaving the view where it is', async ({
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
    expect(composer!.width).toBeCloseTo(await chat.body.evaluate((body) => body.clientWidth), 0);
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

    // The keyboard opens: the page, and the chat's view with it, is 300 px shorter.
    await page.setViewportSize({ width: 390, height: 544 });
    await expect.poll(async () => (await view()).height).toBe(tall - 300);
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
    await expect.poll(async () => (await view()).height).toBe(tall - 300);
    await page.evaluate(() => new Promise((drawn) => requestAnimationFrame(() => requestAnimationFrame(drawn))));
    const after = await view();
    expect(after.top).toBe(before.top);
    expect(after.fromBottom).toBe(before.fromBottom + 300);
  });
});
