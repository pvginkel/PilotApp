/**
 * A link of Pilot's own drawn as the thing's name (F186): in an item's text and its title, in a
 * chat's reply, and inside a control. Its words are the thing's name where they are the link itself
 * or an id alone, any other words kept, cut by the app at 40 characters, at 80 in a chat message
 * with the thing's icon before them, never parted from their first word, a document's the icon the
 * timeline draws for it, its most common ask's (F186.3). A link to another project's thing is drawn
 * the same way; one to what is gone or to nothing stays as written. A block of the same document,
 * `[D2](#D2)`, is drawn as the block's name (F186.6). A press lands on the thing in the page
 * (F185.6), and any other link opens in a new tab. Nothing from outside Pilot becomes a link
 * (F186.7). A done line's title holds it as a span that lands; the steps button's name holds the
 * name alone (→ D182). While a reply streams, the link it ends on is its words until it is whole
 * (F40.4). Off a phone, under the mouse or with the keyboard's focus, a named link has its popover,
 * under it and kept inside the window: the thing's icon and title, its first 43 words, another
 * project's name over them (F186.4); on a phone there is none, and a tap goes straight to the thing
 * (F98.8).
 */

import type { Locator, Page } from '@playwright/test';
import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';
import { attachmentAddress } from '../support/page-objects/timeline-page';
import { projectAddress } from '../support/projects';

const NOTICE = 'A notice.\n';
const ACTION = '```action id=A1\n```\n';
const TENT = 'Which tent we take to the lake this summer, the light dome or the roomy tunnel with its porch and vents';
const FIREWOOD = 'Firewood for the whole week by the lake, split and stacked';
const LONG = `${TENT}, which keeps us dry through the storms the forecast promises for the second week, and how we carry it down the trail`;
const WORDS = Array.from({ length: 45 }, (_, index) => `word${index + 1}`);
const PHONE = { width: 390, height: 844 };
const DECIDE = (id: string) => `\`\`\`decision id=${id}\noptions:\n  - Dome\n  - Tunnel\n\`\`\`\n`;
const ASK = (id: string) => `\`\`\`question id=${id}\n\`\`\`\n`;
const ACT = (id: string) => `\`\`\`action id=${id}\n\`\`\`\n`;
const FONT = 'We need a font.\n\n## Which font?\n\n```decision id=D2\noptions:\n  - Serif\n  - Sans\n```\n\nAs [D2](#D2) asks, and [the font question](#D2) too.\n';

// Invented lines in `claude`'s shapes (backend/tests/fixtures/raw/), each naming its conversation.
const CONVERSATION = '6c3e9a1f-2b7d-4d8e-9f0a-5e1c7b3d2a84';
const line = (value: object) => JSON.stringify({ ...value, session_id: CONVERSATION });
const text = (id: string, words: string) =>
  line({ type: 'assistant', message: { id: `msg_${id}`, content: [{ type: 'text', text: words }] }, parent_tool_use_id: null });
const blockStart = () =>
  line({ type: 'stream_event', event: { type: 'content_block_start', index: 0, content_block: { type: 'text', text: '' } }, parent_tool_use_id: null });
const delta = (words: string) =>
  line({ type: 'stream_event', event: { type: 'content_block_delta', index: 0, delta: { type: 'text_delta', text: words } }, parent_tool_use_id: null });

/** The page's address, which the stage's links are on. */
const origin = () => new URL(process.env.FRONTEND_URL!).origin;

/** The link of the project `id`'s thing at `path`, as text writes it. */
const linkTo = (id: string, path: string) => `${origin()}${projectAddress(id)}/${path}`;

/** The colour the theme gives `token`. */
async function colourOf(page: Page, token: string): Promise<string> {
  return page.evaluate((token) => {
    const probe = document.createElement('span');
    probe.style.color = `hsl(var(--${token}))`;
    document.body.append(probe);
    const colour = getComputedStyle(probe).color;
    probe.remove();
    return colour;
  }, token);
}

const references = (root: Locator) => root.getByTestId('reference');

/** Where `pop` stands against `reference`, the link it shows for, and the window. */
async function placeOf(reference: Locator, pop: Locator) {
  const box = (await pop.boundingBox())!;
  const link = await reference.evaluate((each) => {
    const lines = each.getClientRects();
    return { left: lines[0]!.left, top: lines[0]!.top, bottom: lines[lines.length - 1]!.bottom, width: innerWidth, height: innerHeight };
  });
  return { box, link };
}

/** `pop` stands under `reference`, its left edge at the link's, kept 8px inside the window, over the link where the room under it is short. */
async function expectUnder(reference: Locator, pop: Locator) {
  const { box, link } = await placeOf(reference, pop);
  expect(box.width).toBe(416);
  expect(box.x).toBeCloseTo(Math.max(8, Math.min(link.width - 8 - box.width, link.left)), 0);
  const below = link.bottom + 6 + box.height <= link.height - 8;
  expect(box.y).toBeCloseTo(below ? link.bottom + 6 : link.top - 6 - box.height, 0);
}

test.describe('A link of Pilot’s own', () => {
  test('in an item’s text and title is the thing’s name, its own words kept, another project’s too; what is gone or nothing as written; any other link in a new tab; a press lands', async ({
    page,
    people,
    projects,
    timeline,
    projectHead,
  }) => {
    const me = await people.signIn();
    const other = await projects.makeWithSession({ name: makeUnique('Wood'), members: [me.handle!] });
    const firewood = await projects.place(other, { kind: 'notice', title: FIREWOOD, text: NOTICE });
    const id = await projects.makeWithSession({
      name: makeUnique('Camp'),
      members: [me.handle!],
      tasks: [
        { id: 't1', title: 'Pitch the tent', status: 'in_progress', notes: [] },
        { id: 't2', title: 'Cook', status: 'pending', notes: [] },
      ],
    });
    await projects.savePlan(id, { tasks: [{ id: 't1', title: 'Pitch the tent', status: 'in_progress', notes: [] }], notes: [] });
    const tent = await projects.place(id, { kind: 'notice', title: TENT, text: NOTICE });
    const { seq } = await projects.item(id, tent);
    const { seq: woodSeq } = await projects.item(other, firewood);
    const words = [
      `Read ${linkTo(id, `items/${seq}`)}.`,
      `[As you ruled](${linkTo(id, `items/${seq}-a-wrong-slug`)}), and ${linkTo(other, `items/${woodSeq}`)}.`,
      `Then ${linkTo(id, 'plan/t1')}, not ${linkTo(id, 'plan/t2')} nor ${linkTo(id, 'items/999')}.`,
      'See https://example.com/elsewhere and https://pilot.other-stage.example/projects/camp/items/1, P3 and T1.',
    ].join('\n\n');
    const said = await projects.place(id, { kind: 'notice', title: `Before ${linkTo(id, `items/${seq}`)}`, text: words });
    await timeline.open(id);
    const item = timeline.item(said);

    const drawn = references(item.text);
    await expect(drawn).toHaveText([
      'Which tent we take to the lake this summ…',
      'As you ruled',
      'Firewood for the whole week by the lake…',
      'Pitch the tent',
      linkTo(id, 'plan/t2'),
      linkTo(id, 'items/999'),
    ]);
    const tentLink = await projects.linkAt(`${projectAddress(id)}/items/${seq}`);
    await expect(drawn.first()).toHaveAttribute('href', `${origin()}${tentLink}`);
    await expect(drawn.first()).toHaveClass(/\bref\b/);
    await expect(drawn.first()).toHaveCSS('color', await colourOf(page, 'link'));
    await expect(drawn.first().locator('svg')).toHaveCount(0);
    for (const index of [4, 5]) {
      await expect(drawn.nth(index)).toHaveAttribute('data-named', 'false');
      await expect(drawn.nth(index)).not.toHaveClass(/\bref\b/);
    }
    // Any other link is an ordinary one, another stage's among them, and nothing else links.
    const others = item.text.locator('a:not([data-testid="reference"])');
    await expect(others).toHaveText(['https://example.com/elsewhere', 'https://pilot.other-stage.example/projects/camp/items/1']);
    for (const each of await others.all()) await expect(each).toHaveAttribute('target', '_blank');
    await expect(item.text).toContainText('P3 and T1.');
    // In plain text too: the title.
    await expect(item.title).toHaveText('Before Which tent we take to the lake this summ…');

    await drawn.first().click();
    await expect(timeline.item(tent).root).toHaveClass(/\bflash\b/);
    await expect(page).toHaveURL(tentLink);

    await drawn.nth(4).click();
    await expect(projectHead.plan).toBeVisible();
    const toast = page.getByTestId('app-shell.toast.item');
    await expect(toast).toHaveText(/That task is no longer in the plan/);
    await expect(toast).toHaveAttribute('data-toast-type', 'error');
    await page.keyboard.press('Escape');

    await drawn.nth(2).click();
    await expect(timeline.item(firewood).root).toHaveClass(/\bflash\b/);
    await expect(page).toHaveURL(await projects.linkAt(`${projectAddress(other)}/items/${woodSeq}`));
  });

  test('in a done line’s title is a span that lands; in the steps button’s name the name alone, in the plan’s row a link', async ({
    page,
    people,
    projects,
    timeline,
    projectHead,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Lines'), members: [me.handle!] });
    const tent = await projects.place(id, { kind: 'notice', title: TENT, text: NOTICE });
    const { seq } = await projects.item(id, tent);
    const done = await projects.place(id, { kind: 'action', title: `Pack for ${linkTo(id, `items/${seq}`)}`, text: ACTION });
    await projects.markDone(done, 'A1', 'Packed');
    await projects.savePlan(id, { tasks: [{ id: 't1', title: `Settle ${linkTo(id, `items/${seq}`)}`, status: 'in_progress', notes: [] }], notes: [] });
    await timeline.open(id);

    const title = timeline.item(done).lineTitle;
    await expect(title).toHaveText('Pack for Which tent we take to the lake this summ…');
    const nested = references(title);
    await expect(nested).toHaveAttribute('role', 'link');
    await expect(nested).toHaveClass(/\bref\b/);

    await expect(projectHead.step).toContainText('Settle Which tent we take to the lake this summ…');
    await expect(references(projectHead.step)).toHaveCount(0);
    await projectHead.step.click();
    await expect(references(projectHead.planSteps)).toHaveText(['Which tent we take to the lake this summ…']);
    await page.keyboard.press('Escape');

    await nested.click();
    await expect(timeline.item(tent).root).toHaveClass(/\bflash\b/);
    await expect(page).toHaveURL(await projects.linkAt(`${projectAddress(id)}/items/${seq}`));
  });

  test('whose address holds an escape that does not decode is any other link, in an item, its title and a person’s message, and such a quote no quote', async ({
    people,
    projects,
    timeline,
    chat,
    chats,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Escape'), members: [me.handle!] });
    const sale = `${origin()}/projects/50%off/items/1`;
    const lone = `${origin()}/projects/50%/items/1`;
    const later = linkTo(id, 'items/1%zz');
    const said = await projects.place(id, { kind: 'notice', title: `Before ${lone}`, text: `Read ${sale}, [the sale](${sale}) and ${later}.\n` });
    await chats.start(id, `About ${sale} and [that quote](pilot-quote:item/%zz).`);
    await timeline.open(id);

    const item = timeline.item(said);
    await expect(references(item.text)).toHaveCount(0);
    const links = item.text.locator('a');
    await expect(links).toHaveText([sale, 'the sale', later]);
    for (const each of await links.all()) await expect(each).toHaveAttribute('target', '_blank');
    await expect(item.title).toHaveText(`Before ${lone}`);
    await expect(references(item.title)).toHaveCount(0);
    await expect(chat.messageTexts).toHaveText(`About ${sale} and that quote.`);
    await expect(references(chat.messageTexts)).toHaveCount(0);
    await expect(chat.messageTexts.getByTestId('chat.quote')).toHaveCount(0);
  });

  test('to a block of the same document, `[D2](#D2)`, is the block’s name where its words are its id, other words kept', async ({
    people,
    projects,
    timeline,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Font'), members: [me.handle!] });
    const font = await projects.place(id, { kind: 'decision', title: 'The font', text: FONT });
    await timeline.open(id);

    await expect(references(timeline.item(font).root)).toHaveText(['Which font?', 'the font question']);
  });

  test('to a block of the same document, `[D2](#D2)`, is the block’s name in a document’s tab, the project document and the draft too', async ({
    people,
    projects,
    overlay,
    projectHead,
    panel,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Fonts'), members: [me.handle!] });
    const font = await projects.place(id, { kind: 'document', title: 'The font', text: FONT });
    await overlay.open(id, font);
    await expect(references(overlay.root)).toHaveText(['Which font?', 'the font question']);

    await projects.saveProjectDocument(id, 'draft', `# The plan\n\n${FONT}`);
    await overlay.openProjectDocument(id, 'draft');
    await expect(references(overlay.root)).toHaveText(['Which font?', 'the font question']);

    const { id: draft } = await projects.makeDraft({ members: [me.handle!] });
    await projects.saveProjectDocument(draft, 'draft', `# The plan\n\n${FONT}`);
    const read = panel.readDraft();
    await projectHead.open(draft);
    await read;
    await expect(references(panel.draft.root)).toHaveText(['Which font?', 'the font question']);
  });

  test('to the dashboard, `[the dashboard](#dash)`, in a document opens the dashboard, never read as a block', async ({
    people,
    projects,
    timeline,
    dashboard,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Dash'), members: [me.handle!] });
    const font = await projects.place(id, { kind: 'decision', title: 'The font', text: `${FONT}\nSee [the dashboard](#dash).\n` });
    await timeline.open(id);
    const item = timeline.item(font);
    await expect(references(item.root)).toHaveText(['Which font?', 'the font question']);

    await item.root.getByRole('link', { name: 'the dashboard' }).click();
    await expect(dashboard.screen).toBeVisible();
  });

  test('longer than the server’s read takes stays as written alone, a link read beside it still its thing’s name', async ({ people, projects, timeline }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Long'), members: [me.handle!] });
    const stove = await projects.place(id, { kind: 'notice', title: 'The stove', text: NOTICE });
    const { seq } = await projects.item(id, stove);
    const long = `${origin()}${projectAddress(id)}#dash/${'x'.repeat(2100)}`;
    const said = await projects.place(id, { kind: 'notice', title: 'Both', text: `See ${linkTo(id, `items/${seq}`)} and ${long}\n` });
    await timeline.open(id);

    const drawn = references(timeline.item(said).text);
    await expect(drawn).toHaveText(['The stove', long]);
    await expect(drawn.nth(1)).toHaveAttribute('data-named', 'false');
  });

  test('to an item that comes later is as written until it comes, then its name, the timeline kept live', async ({ people, projects, timeline }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Later'), members: [me.handle!] });
    const said = await projects.place(id, { kind: 'notice', title: 'Ahead', text: NOTICE });
    const { seq } = await projects.item(id, said);
    const ahead = await projects.place(id, { kind: 'notice', title: 'Ahead again', text: `Next comes ${linkTo(id, `items/${seq + 2}`)}.\n` });
    await timeline.open(id);
    const drawn = references(timeline.item(ahead).text);
    await expect(drawn).toHaveText([linkTo(id, `items/${seq + 2}`)]);
    await expect(drawn).toHaveAttribute('data-named', 'false');

    await projects.place(id, { kind: 'notice', title: 'The stove', text: NOTICE });
    await expect(drawn).toHaveText(['The stove']);
  });

  test('in a chat’s reply is the thing’s icon and name, cut at 80; while the reply streams, the link it ends on is its words until whole; its popover keeps inside the window', async ({
    page,
    people,
    projects,
    controller,
    timeline,
    chat,
    chats,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({
      name: makeUnique('Reply'),
      members: [me.handle!],
      tasks: [{ id: 't1', title: 'Pitch the tent', status: 'in_progress', notes: [] }],
    });
    const tent = await projects.place(id, { kind: 'notice', title: TENT, text: NOTICE });
    const { seq } = await projects.item(id, tent);
    const link = linkTo(id, `items/${seq}`);
    await timeline.open(id);
    const { session } = await chats.start(id, 'What first?');

    await controller.play(chats.store, session, [blockStart(), delta(`Take ${link}`)]);
    await expect(chat.phantom).toHaveText(`Take ${link}`);
    await expect(references(chat.phantom)).toHaveCount(0);
    await controller.play(chats.store, session, [delta(' first.')]);
    await expect(references(chat.phantom)).toHaveText(['Which tent we take to the lake this summer, the light dome or the roomy tunnel w…']);

    const words = `Take ${link} first, then ${linkTo(id, 'plan/t1')}.`;
    await controller.play(chats.store, session, [text('one', words)]);
    await expect(chat.phantom).toHaveCount(0);
    const drawn = references(chat.texts);
    await expect(drawn).toHaveText(['Which tent we take to the lake this summer, the light dome or the roomy tunnel w…', 'Pitch the tent']);
    for (const [each, first] of [
      [drawn.first(), 'Which'],
      [drawn.nth(1), 'Pitch'],
    ] as const) {
      const lead = each.locator('.ref-lead');
      await expect(lead).toHaveText(first);
      await expect(lead).toHaveCSS('white-space', 'nowrap');
      await expect(lead.locator('svg.ref-icon')).toHaveCount(1);
    }
    const [icon, font] = await drawn.first().evaluate((each) => [
      each.querySelector('svg')!.getBoundingClientRect().width,
      parseFloat(getComputedStyle(each).fontSize),
    ]);
    expect(icon).toBeCloseTo(font * 0.8, 1);

    // In the side panel, its popover moves left to keep inside the window.
    await drawn.first().hover();
    const pop = page.getByTestId('reference.popover');
    await expect(pop).toBeVisible();
    await expectUnder(drawn.first(), pop);
    const placed = await placeOf(drawn.first(), pop);
    expect(placed.link.left + placed.box.width).toBeGreaterThan(placed.link.width - 8);
    expect(placed.box.x + placed.box.width).toBeCloseTo(placed.link.width - 8, 0);
  });

  test('to a document in a chat’s reply has the icon the timeline draws for it, its most common ask’s, a tie going to a decision or a question before an action', async ({
    people,
    projects,
    controller,
    timeline,
    chat,
    chats,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Asks'), members: [me.handle!] });
    // Each document's first ask is another than its icon's, and a decision and a question share the bubble.
    const documents = [
      { title: 'Actions tie decisions', asks: [ACT('A1'), DECIDE('D1')], icon: 'message-circle-question' },
      { title: 'Actions tie questions', asks: [ACT('A1'), ASK('Q1')], icon: 'message-circle-question' },
      { title: 'Actions lead', asks: [DECIDE('D1'), ACT('A1'), ACT('A2')], icon: 'hand' },
    ];
    const placed: string[] = [];
    for (const { title, asks } of documents) placed.push(await projects.place(id, { kind: 'document', title, text: asks.join('\n') }));
    const links: string[] = [];
    for (const item of placed) links.push(linkTo(id, `items/${(await projects.item(id, item)).seq}`));
    await timeline.open(id);
    const { session } = await chats.start(id, 'Which first?');

    await controller.play(chats.store, session, [text('one', `See ${links.join(', ')}.`)]);
    const drawn = references(chat.texts);
    await expect(drawn).toHaveText(documents.map(({ title }) => title));
    for (const [index, { icon }] of documents.entries()) {
      const head = timeline.item(placed[index]!).kind.locator('svg.icon');
      const linked = drawn.nth(index).locator('svg.ref-icon');
      await expect(head).toHaveClass(new RegExp(`\\blucide-${icon}\\b`));
      await expect(linked).toHaveClass(new RegExp(`\\blucide-${icon}\\b`));
      expect(await linked.innerHTML()).toBe(await head.innerHTML());
    }
  });

  test('off a phone has its popover under the mouse and with the keyboard’s focus: the thing’s icon and title, its first 43 words, another project’s name; none for what is gone or nothing', async ({
    page,
    people,
    projects,
    timeline,
  }) => {
    const me = await people.signIn();
    const otherName = makeUnique('Wood');
    const other = await projects.makeWithSession({ name: otherName, members: [me.handle!] });
    const firewood = await projects.place(other, { kind: 'notice', title: FIREWOOD, text: NOTICE });
    const pitch = { id: 't1', title: 'Pitch the tent', status: 'in_progress' as const, notes: [{ id: 'n1', summary: 'Mind the slope', content: 'The ground falls to the lake.' }] };
    const id = await projects.makeWithSession({
      name: makeUnique('Camp'),
      members: [me.handle!],
      tasks: [pitch, { id: 't2', title: 'Cook', status: 'pending', notes: [] }],
    });
    await projects.savePlan(id, { tasks: [pitch], notes: [] });
    const tent = await projects.place(id, { kind: 'notice', title: LONG, text: `${WORDS.join(' ')}\n` });
    const [map] = await projects.attach(tent, [{ title: 'Route map', filename: 'route.pdf', content_type: 'application/pdf', content: Buffer.alloc(2048) }]);
    const { seq } = await projects.item(id, tent);
    const { seq: woodSeq } = await projects.item(other, firewood);
    const words = [
      `Read ${linkTo(id, `items/${seq}`)}, [as you ruled](${linkTo(id, `items/${seq}`)}).`,
      `Then ${linkTo(other, `items/${woodSeq}`)} and ${linkTo(id, 'plan/t1')}.`,
      `Not ${linkTo(id, 'plan/t2')} nor ${linkTo(id, 'items/999')}, but ${origin()}${await projects.linkAt(attachmentAddress(id, tent, map))}.`,
    ].join('\n\n');
    const said = await projects.place(id, { kind: 'notice', title: 'The plan', text: words });
    await timeline.open(id);
    const drawn = references(timeline.item(said).text);
    for (const index of [0, 1, 2, 3, 6]) await expect(drawn.nth(index)).toHaveAttribute('data-named', 'true');
    const pop = page.getByTestId('reference.popover');
    const title = pop.getByTestId('reference.popover.title');
    const text = pop.getByTestId('reference.popover.text');
    const project = pop.getByTestId('reference.popover.project');

    await drawn.nth(0).hover();
    await expect(pop).toBeVisible();
    await expect(pop).toHaveAttribute('role', 'tooltip');
    await expect(drawn.nth(0)).toHaveAttribute('aria-describedby', (await pop.getAttribute('id'))!);
    await expectUnder(drawn.nth(0), pop);
    await expect(title).toHaveText(LONG);
    await expect(text).toHaveText(`${WORDS.slice(0, 43).join(' ')}…`);
    await expect(project).toHaveCount(0);
    // The icon, 15px, in the softer blue of an item's kind in its head; the title semibold, three lines at most.
    const icon = title.locator('svg');
    expect((await icon.boundingBox())!.width).toBeCloseTo(15, 0);
    await expect(icon).toHaveCSS('color', await colourOf(page, 'primary-muted-foreground'));
    await expect(title.locator('b')).toHaveCSS('font-weight', '600');
    const [shown, whole, line] = await title.evaluate((each) => [each.clientHeight, each.scrollHeight, parseFloat(getComputedStyle(each).lineHeight)]);
    expect(shown).toBeCloseTo(3 * line, 0);
    expect(whole).toBeGreaterThan(shown);
    await expect(text).toHaveCSS('color', await colourOf(page, 'muted-foreground'));

    await page.mouse.move(0, 0);
    await expect(pop).toHaveCount(0);
    await expect(drawn.nth(0)).not.toHaveAttribute('aria-describedby');

    // A link with words of its own has it too.
    await drawn.nth(1).hover();
    await expect(title).toHaveText(LONG);
    await drawn.nth(2).hover();
    await expect(title).toHaveText(FIREWOOD);
    await expect(project).toHaveText(otherName);
    await expect(project.locator('svg')).toHaveCount(1);
    await drawn.nth(3).hover();
    await expect(title).toHaveText('Pitch the tent');
    await expect(text).toHaveText('Mind the slope. The ground falls to the lake.');
    await expect(project).toHaveCount(0);
    // An attachment that is no text shows its type and size.
    await drawn.nth(6).hover();
    await expect(title).toHaveText('Route map');
    await expect(text).toHaveText('application/pdf · 2 KB');
    // What is gone and nothing have none.
    for (const index of [4, 5]) {
      await drawn.nth(index).hover();
      await expect(pop).toHaveCount(0);
    }

    // With the keyboard's focus.
    await drawn.nth(0).focus();
    await page.keyboard.press('Shift+Tab');
    await page.keyboard.press('Tab');
    await expect(drawn.nth(0)).toBeFocused();
    await expect(title).toHaveText(LONG);
    await expectUnder(drawn.nth(0), pop);
    await page.keyboard.press('Tab');
    await expect(drawn.nth(1)).toBeFocused();
    await expect(title).toHaveText(LONG);
    await page.keyboard.press('Tab');
    await expect(title).toHaveText(FIREWOOD);

    // The focus leaving the link takes it away, and so does a scroll under it.
    await drawn.nth(2).blur();
    await expect(pop).toHaveCount(0);
    await drawn.nth(1).focus();
    await page.keyboard.press('Tab');
    await expect(title).toHaveText(FIREWOOD);
    await timeline.root.evaluate((root) => root.dispatchEvent(new Event('scroll')));
    await expect(pop).toHaveCount(0);

    // One at a time: the link under the mouse takes it from the one with the focus.
    await drawn.nth(0).hover();
    await expect(pop).toHaveCount(1);
    await expect(title).toHaveText(LONG);
    // A press goes, and takes it with it.
    await drawn.nth(0).click();
    await expect(timeline.item(tent).root).toHaveClass(/\bflash\b/);
    await expect(pop).toHaveCount(0);
  });
});

test.describe('A link of Pilot’s own on a phone', () => {
  test.use({ viewport: PHONE, hasTouch: true });

  test('has no popover, and a tap goes straight to the thing', async ({ page, people, projects, timeline }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Phone'), members: [me.handle!] });
    const tent = await projects.place(id, { kind: 'notice', title: TENT, text: NOTICE });
    const { seq } = await projects.item(id, tent);
    const said = await projects.place(id, { kind: 'notice', title: 'Ahead', text: `Read ${linkTo(id, `items/${seq}`)}.\n` });
    await timeline.open(id);
    const drawn = references(timeline.item(said).text);
    await expect(drawn).toHaveAttribute('data-named', 'true');
    const pop = page.getByTestId('reference.popover');

    await drawn.hover();
    await drawn.focus();
    await expect(pop).toHaveCount(0);
    await drawn.tap();
    await expect(timeline.item(tent).root).toHaveClass(/\bflash\b/);
    await expect(page).toHaveURL(await projects.linkAt(`${projectAddress(id)}/items/${seq}`));
    await expect(pop).toHaveCount(0);
  });
});
