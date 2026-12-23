/**
 * A link of Pilot's own drawn as the thing's name (F186): in an item's text and its title, in a
 * document, the plan and a block's lines, in a chat's reply, and inside a control. Its words are the
 * thing's name where they are the link itself, an id alone or the thing's own path after its
 * project's folder, short or with slugs, any other words kept (F186.6), cut by the app at 80
 * characters, the thing's icon before them wherever it is a link, never parted from their first word
 * nor from a "(" written against the link, a document's the icon the timeline draws for it, its most
 * common ask's (F186.3). A link to another project's thing is drawn the same way. One to what is
 * gone, or to nothing, is a broken link in the destructive red with `Link2Off`, a gone thing by its
 * name, a link to nothing by its words; an address of the app's that names no thing, and a link
 * until it is read, stays as written (F186.5). A block of the same document, `[D2](#D2)`, is drawn
 * as the block's name (F186.6). A press lands on the thing in the page (F185.6), and any other link
 * opens in a new tab. Nothing from outside Pilot becomes a link (F186.7). A done line's title holds
 * it as a span that lands; the steps button's name holds the name alone (→ D182). While a reply
 * streams, the link it ends on is its words until it is whole (F40.4). Off a phone, under the mouse
 * or with the keyboard's focus, a named link has its popover, under it at its longest line's left
 * and kept inside the window: the thing's icon and title, its first 43 words, another project's
 * name over them (F186.4); an Esc hides it before what lies under it, the link keeping the focus
 * (F110). On a phone there is none, and a tap goes straight to the thing (F98.8).
 */

import type { Locator, Page } from '@playwright/test';
import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';
import { conversationAddress } from '../support/page-objects/conversation-page';
import { debriefAddress } from '../support/page-objects/debrief-page';
import { sessionLogAddress } from '../support/page-objects/session-log-page';
import { attachmentAddress } from '../support/page-objects/timeline-page';
import { projectAddress } from '../support/projects';

const NOTICE = 'A notice.\n';
const ACTION = '```action id=A1\n```\n';
const TENT = 'Which tent we take to the lake this summer, the light dome or the roomy tunnel with its porch and vents';
const FIREWOOD = 'Firewood for the whole week by the lake, split and stacked';
/** TENT as a link to it is drawn, cut at 80. */
const TENT_CUT = 'Which tent we take to the lake this summer, the light dome or the roomy tunnel w…';
/** A name of one word, wider than a phone's column and the side panel's least width. */
const ONE_WORD = 'firewood_for_the_whole_week_by_the_lake_split_and_stacked_under_the_tarp.md';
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

/** That each of `drawn` is the thing's icon, then `words`. */
async function expectIconed(drawn: Locator, words: string) {
  for (const each of await drawn.all()) {
    await expect(each).toHaveText(words);
    await expect(each).toHaveClass(/\bref\b/);
    const lead = each.locator('.ref-lead');
    await expect(lead).toHaveCSS('white-space', 'nowrap');
    await expect(lead.locator('svg.ref-icon')).toHaveCount(1);
  }
}

/** That each of `drawn` is a broken link, `words` in the theme's destructive red after `Link2Off`, with no popover. */
async function expectBroken(page: Page, drawn: Locator, words: string) {
  for (const each of await drawn.all()) {
    await expect(each).toHaveText(words);
    await expect(each).toHaveAttribute('data-broken', 'true');
    await expect(each).toHaveAttribute('data-named', 'false');
    await expect(each).toHaveClass(/\bbroken\b/);
    await expect(each).toHaveCSS('color', await colourOf(page, 'destructive-text'));
    await expect(each.locator('.ref-lead svg.ref-icon')).toHaveClass(/\blucide-link2-off\b/);
  }
}

/**
 * That `reference`, written against a "(" before it, keeps its icon and its words' first word on the
 * "("'s line at every width of the block it is in, from its own down to the least that still holds
 * the "(", the icon and that word, and that at one of them the line breaks right before the "("
 * (F186.3).
 */
async function expectNeverParted(reference: Locator) {
  const { parted, carried } = await reference.evaluate((each) => {
    const before = each.previousSibling as Text;
    if (!before.data.endsWith('(')) throw new Error(`No "(" before the link: ${before.data}`);
    const words = each.querySelector('.ref-lead')!.nextSibling as Text;
    let block = each.parentElement!;
    while (getComputedStyle(block).display.startsWith('inline')) block = block.parentElement!;
    const rectOf = (text: Text, at: number) => {
      const range = document.createRange();
      range.setStart(text, at);
      range.setEnd(text, at + 1);
      return range.getBoundingClientRect();
    };
    const icon = each.querySelector('.ref-icon')!;
    const end = words.data.search(/\s|$/) - 1;
    const least = Math.ceil(rectOf(words, end).right - rectOf(before, before.length - 1).left) + 2;
    const parted: number[] = [];
    let carried = false;
    for (let width = Math.floor(block.getBoundingClientRect().width); width >= least; width -= 1) {
      block.style.width = `${width}px`;
      const mark = rectOf(before, before.length - 1);
      const word = rectOf(before, before.length - 3);
      const held = [icon.getBoundingClientRect(), rectOf(words, 0)];
      if (held.some((rect) => rect.top > mark.top + mark.height / 2)) parted.push(width);
      if (mark.top > word.top + word.height / 2) carried = true;
    }
    block.style.width = '';
    return { parted, carried };
  });
  expect(parted).toEqual([]);
  expect(carried).toBe(true);
}

/** `reference`'s lines in the window, top to bottom: its rects joined where they share a line, which the browser may give several. */
function linesOf(reference: Locator) {
  return reference.evaluate((each) => {
    const lines: { left: number; right: number; top: number; bottom: number }[] = [];
    for (const rect of Array.from(each.getClientRects())) {
      const middle = (rect.top + rect.bottom) / 2;
      const line = lines.find((one) => one.top <= middle && middle <= one.bottom);
      if (line === undefined) lines.push({ left: rect.left, right: rect.right, top: rect.top, bottom: rect.bottom });
      else Object.assign(line, { left: Math.min(line.left, rect.left), right: Math.max(line.right, rect.right), top: Math.min(line.top, rect.top), bottom: Math.max(line.bottom, rect.bottom) });
    }
    return lines.map((line) => ({ ...line, width: line.right - line.left }));
  });
}

/** That `reference` wraps inside `within`, each of its lines within its left and right edges. */
async function expectHeldIn(reference: Locator, within: Locator) {
  const box = (await within.boundingBox())!;
  const lines = await linesOf(reference);
  expect(lines.length).toBeGreaterThan(1);
  for (const line of lines) {
    expect(line.left).toBeGreaterThanOrEqual(box.x - 0.5);
    expect(line.right).toBeLessThanOrEqual(box.x + box.width + 0.5);
  }
}

/** Where `pop` stands against `reference`, the link it shows for, its longest line's left, and the window. */
async function placeOf(reference: Locator, pop: Locator) {
  const box = (await pop.boundingBox())!;
  const lines = await linesOf(reference);
  const longest = lines.reduce((widest, line) => (line.width > widest.width ? line : widest));
  const view = await reference.evaluate(() => ({ width: innerWidth, height: innerHeight }));
  const link = { left: longest.left, top: lines[0]!.top, bottom: lines[lines.length - 1]!.bottom, ...view };
  return { box, link, lines };
}

/**
 * `pop` stands under `reference`, its left edge at the left of the link's longest line, the link's
 * own on one line, kept 8px inside the window, over the link where the room under it is short.
 */
async function expectUnder(reference: Locator, pop: Locator) {
  const { box, link } = await placeOf(reference, pop);
  expect(box.width).toBe(416);
  expect(box.x).toBeCloseTo(Math.max(8, Math.min(link.width - 8 - box.width, link.left)), 0);
  const below = link.bottom + 6 + box.height <= link.height - 8;
  expect(box.y).toBeCloseTo(below ? link.bottom + 6 : link.top - 6 - box.height, 0);
}

test.describe('A link of Pilot’s own', () => {
  test('in an item’s text and title is the thing’s icon and name, cut at 80, its own words kept with the icon, another project’s too; what is gone a broken link by its name, nothing by its words; any other link in a new tab; a press lands', { tag: '@core' }, async ({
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
    await expect(drawn).toHaveText([TENT_CUT, 'As you ruled', FIREWOOD, 'Pitch the tent', 'Cook', linkTo(id, 'items/999')]);
    const tentLink = await projects.linkAt(`${projectAddress(id)}/items/${seq}`);
    await expect(drawn.first()).toHaveAttribute('href', `${origin()}${tentLink}`);
    await expect(drawn.first()).toHaveCSS('color', await colourOf(page, 'link'));
    for (const index of [0, 1, 2, 3]) {
      await expect(drawn.nth(index)).toHaveAttribute('data-named', 'true');
      await expect(drawn.nth(index)).toHaveAttribute('data-broken', 'false');
    }
    await expectIconed(drawn.first(), TENT_CUT);
    // A link with words of its own has the icon too.
    await expectIconed(drawn.nth(1), 'As you ruled');
    // The removed task by its title, the link to nothing by its words.
    await expectBroken(page, drawn.nth(4), 'Cook');
    await expectBroken(page, drawn.nth(5), linkTo(id, 'items/999'));
    // Any other link is an ordinary one, another stage's among them, and nothing else links.
    const others = item.text.locator('a:not([data-testid="reference"])');
    await expect(others).toHaveText(['https://example.com/elsewhere', 'https://pilot.other-stage.example/projects/camp/items/1']);
    for (const each of await others.all()) await expect(each).toHaveAttribute('target', '_blank');
    await expect(item.text).toContainText('P3 and T1.');
    // In plain text too: the title.
    await expect(item.title).toHaveText(`Before ${TENT_CUT}`);
    await expectIconed(references(item.title), TENT_CUT);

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

  test('in a done line’s title is a span that lands, with the icon; in the steps button’s name the name alone, in the plan’s row a link with the icon', async ({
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
    await expect(title).toHaveText(`Pack for ${TENT_CUT}`);
    const nested = references(title);
    await expect(nested).toHaveAttribute('role', 'link');
    await expectIconed(nested, TENT_CUT);

    await expect(projectHead.step).toContainText(`Settle ${TENT_CUT}`);
    await expect(references(projectHead.step)).toHaveCount(0);
    await expect(projectHead.step.locator('svg.ref-icon')).toHaveCount(0);
    await projectHead.step.click();
    await expectIconed(references(projectHead.planSteps), TENT_CUT);
    await page.keyboard.press('Escape');

    await nested.click();
    await expect(timeline.item(tent).root).toHaveClass(/\bflash\b/);
    await expect(page).toHaveURL(await projects.linkAt(`${projectAddress(id)}/items/${seq}`));
  });

  test('is the thing’s icon and its name cut at 80 wherever it is a link: a document’s prose, the handbook and the project document, the plan’s own notes, a block’s option line and a proposal', async ({
    page,
    people,
    projects,
    timeline,
    overlay,
    projectHead,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Everywhere'), members: [me.handle!] });
    const tent = await projects.place(id, { kind: 'notice', title: TENT, text: NOTICE });
    const link = linkTo(id, `items/${(await projects.item(id, tent)).seq}`);
    await projects.savePlan(id, {
      tasks: [{ id: 't1', title: 'Pitch the tent', status: 'in_progress', notes: [] }],
      notes: [{ id: 'n1', summary: `Mind ${link}`, content: `Before ${link}.` }],
    });
    const decision = await projects.place(id, { kind: 'decision', title: 'Which way?', text: `Choose.\n\n\`\`\`decision id=D1\noptions:\n  - Take ${link}\n  - Leave it\n\`\`\`\n` });
    const confirmation = await projects.place(id, {
      kind: 'confirmation',
      title: 'Push?',
      text: `The tag is cut.\n\n\`\`\`decision id=C1\ntype: confirmation\nproposal: Push ${link}\nbecause: auto-pilot-off\n\`\`\`\n`,
    });
    const document = await projects.place(id, { kind: 'document', title: 'The trip', text: `We go with ${link}.\n` });
    await projects.saveProjectDocument(id, 'handbook', `# Camp rules\n\nMind ${link}.\n`);
    await projects.saveProjectDocument(id, 'draft', `# The plan\n\nFirst ${link}.\n`);
    await timeline.open(id);

    // A block's option line holds it inside its button, a span with the link's role.
    const option = references(timeline.item(decision).block.options);
    await expect(option).toHaveAttribute('role', 'link');
    await expectIconed(option, TENT_CUT);
    await expectIconed(references(timeline.item(confirmation).block.proposal), TENT_CUT);
    await projectHead.notesButton.click();
    await expect(references(projectHead.notes)).toHaveCount(2);
    await expectIconed(references(projectHead.notes), TENT_CUT);
    await page.keyboard.press('Escape');

    await overlay.open(id, document);
    await expectIconed(references(overlay.root), TENT_CUT);
    await overlay.openProjectDocument(id, 'handbook');
    await expectIconed(references(overlay.root), TENT_CUT);
    await overlay.openProjectDocument(id, 'draft');
    await expectIconed(references(overlay.root), TENT_CUT);
  });

  test('whose words are its own path after the project’s folder, short or with slugs, its ids deciding, is the thing’s icon and name; another thing’s path is words of its own', async ({
    people,
    projects,
    timeline,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({
      name: makeUnique('Paths'),
      members: [me.handle!],
      tasks: [{ id: 't1', title: 'Pitch the tent', status: 'in_progress', notes: [] }],
    });
    await projects.savePlan(id, {
      tasks: [{ id: 't1', title: 'Pitch the tent', status: 'in_progress', notes: [{ id: 'n1', summary: 'Mind the slope', content: 'It falls to the lake.' }] }],
      notes: [{ id: 'n2', summary: 'Bring the map', content: 'The trail forks.' }],
    });
    const tent = await projects.place(id, { kind: 'notice', title: TENT, text: NOTICE });
    const { seq } = await projects.item(id, tent);
    const [map] = await projects.attach(tent, [{ title: 'Route map', filename: 'route.pdf', content_type: 'application/pdf', content: Buffer.alloc(2048) }]);
    const font = await projects.place(id, { kind: 'decision', title: 'The font', text: FONT });
    const { seq: fontSeq } = await projects.item(id, font);
    await projects.saveProjectDocument(id, 'handbook', '# Camp rules\n\nBe kind.\n');
    await projects.saveProjectDocument(id, 'journal', '# Trip log\n\nDay one.\n');
    await projects.saveProjectDocument(id, 'draft', `# The plan\n\n${FONT}`);
    const attachment = `${origin()}${await projects.linkAt(attachmentAddress(id, tent, map))}`;
    const path = new URL(attachment).pathname.split('/').slice(3).join('/');
    const paths = [
      [`plan/t1`, linkTo(id, 'plan/t1-pitch-the-tent'), 'Pitch the tent'],
      [`plan/t1-pitch-the-tent`, linkTo(id, 'plan/t1'), 'Pitch the tent'],
      [`plan/t1-an-old-title`, linkTo(id, 'plan/t1-pitch-the-tent'), 'Pitch the tent'],
      [`plan/notes/n1`, linkTo(id, 'plan/notes/n1-mind-the-slope'), 'Mind the slope'],
      [`plan/notes/n2-bring-the-map`, linkTo(id, 'plan/notes/n2'), 'Bring the map'],
      [`items/${seq}-which-tent`, linkTo(id, `items/${seq}`), TENT_CUT],
      [`inbox/${seq}-which-tent`, linkTo(id, `items/${seq}-which-tent`), TENT_CUT],
      [`items/${fontSeq}/blocks/D2`, linkTo(id, `items/${fontSeq}-the-font/blocks/D2-which-font`), 'Which font?'],
      ['handbook', linkTo(id, 'handbook'), 'Camp rules'],
      ['journal', linkTo(id, 'journal'), 'Trip log'],
      ['project', linkTo(id, 'project'), 'The plan'],
      ['project/blocks/D2-which-font', linkTo(id, 'project/blocks/D2'), 'Which font?'],
      [path, attachment, 'Route map'],
      // Words of its own: another thing's path, and a path of the right shape on another id.
      ['plan/notes/n2', linkTo(id, 'plan/notes/n1'), 'plan/notes/n2'],
      [`items/${seq}/blocks/D2`, linkTo(id, `items/${fontSeq}/blocks/D2`), `items/${seq}/blocks/D2`],
    ] as const;
    const said = await projects.place(id, { kind: 'notice', title: 'Paths', text: `${paths.map(([words, link]) => `[${words}](${link})`).join(', ')}.\n` });
    await timeline.open(id);

    const drawn = references(timeline.item(said).text);
    await expect(drawn).toHaveText(paths.map(([, , name]) => name));
    for (const [index, [, , name]] of paths.entries()) await expectIconed(drawn.nth(index), name);
  });

  test('to what is gone or to nothing is a broken link: a removed task, a struck note and an ask the draft dropped by their names, a link to nothing by its words, one with words of its own keeping them, in a link and in a span alike, in both themes; an address of the app’s that names no thing stays as written', async ({
    page,
    people,
    projects,
    timeline,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({
      name: makeUnique('Broken'),
      members: [me.handle!],
      tasks: [
        { id: 't1', title: 'Pitch the tent', status: 'in_progress', notes: [{ id: 'n1', summary: 'Mind the slope', content: 'It falls to the lake.' }] },
        { id: 't2', title: 'Cook', status: 'pending', notes: [] },
      ],
    });
    await projects.savePlan(id, { tasks: [{ id: 't1', title: 'Pitch the tent', status: 'in_progress', notes: [] }], notes: [] });
    await projects.saveProjectDocument(id, 'draft', '# The plan\n\nA week by the lake.\n');
    const session = crypto.randomUUID();
    const pages = [
      `${origin()}${sessionLogAddress(id, session)}`,
      `${origin()}${debriefAddress(id, session)}`,
      `${origin()}${conversationAddress(id, crypto.randomUUID())}`,
    ];
    const nothing = `${origin()}/projects/no-such-camp/items/1`;
    const words = [
      `Not ${linkTo(id, 'plan/t2-cook')}, ${linkTo(id, 'plan/notes/n1')}, ${linkTo(id, 'project/blocks/D1-where-do-we-sleep')}, ${linkTo(id, 'items/999')} nor ${nothing}.`,
      `[The cooking](${linkTo(id, 'plan/t2')}) is off.`,
      `See ${pages.join(', ')}.`,
    ].join('\n\n');
    const said = await projects.place(id, { kind: 'notice', title: 'Gone', text: words });
    const option = await projects.place(id, { kind: 'decision', title: 'Which?', text: `\`\`\`decision id=D1\noptions:\n  - Take ${linkTo(id, 'plan/t2')}\n  - Leave it\n\`\`\`\n` });
    await timeline.open(id);

    const drawn = references(timeline.item(said).text);
    await expect(drawn).toHaveText(['Cook', 'Mind the slope', 'D1', linkTo(id, 'items/999'), nothing, 'The cooking', ...pages]);
    for (const [index, name] of ['Cook', 'Mind the slope', 'D1', linkTo(id, 'items/999'), nothing, 'The cooking'].entries()) {
      await expectBroken(page, drawn.nth(index), name);
    }
    const nested = references(timeline.item(option).block.options);
    await expect(nested).toHaveAttribute('role', 'link');
    await expectBroken(page, nested, 'Cook');
    // Underlined under the mouse in the same red, with no popover.
    await drawn.first().hover();
    await expect(drawn.first()).toHaveCSS('text-decoration-line', 'underline');
    await expect(drawn.first()).toHaveCSS('text-decoration-color', await colourOf(page, 'destructive-text'));
    await expect(page.getByTestId('reference.popover')).toHaveCount(0);
    // A session's log, its debrief and a conversation name no thing of the record's, and open in the page.
    for (const index of [6, 7, 8]) {
      await expect(drawn.nth(index)).toHaveAttribute('data-broken', 'false');
      await expect(drawn.nth(index)).toHaveAttribute('data-named', 'false');
      await expect(drawn.nth(index)).not.toHaveClass(/\bref\b/);
      await expect(drawn.nth(index).locator('svg')).toHaveCount(0);
    }

    await page.evaluate(() => (document.documentElement.dataset.theme = 'dark'));
    await expectBroken(page, drawn.first(), 'Cook');
  });

  test('never parts from a "(" written against it, at any width: in a chat message, an item’s text, and as a broken link; in an item’s title, which stands on one line, it is drawn too', async ({
    people,
    projects,
    timeline,
    chat,
    chats,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({
      name: makeUnique('Wrap'),
      members: [me.handle!],
      tasks: [
        { id: 't1', title: 'Pitch the tent', status: 'in_progress', notes: [] },
        { id: 't2', title: 'Cook', status: 'pending', notes: [] },
      ],
    });
    await projects.savePlan(id, { tasks: [{ id: 't1', title: 'Pitch the tent', status: 'in_progress', notes: [] }], notes: [] });
    const task = linkTo(id, 'plan/t1');
    const gone = linkTo(id, 'plan/t2');
    const said = await projects.place(id, { kind: 'notice', title: `Mind the poles (${task}) before dark`, text: `Mind the poles (${task}) before dark, not the stove (${gone}) after.\n` });
    await chats.start(id, `Mind the poles (${task}) before dark.`);
    await timeline.open(id);

    const item = timeline.item(said);
    const drawn = references(item.text);
    await expect(drawn).toHaveText(['Pitch the tent', 'Cook']);
    await expectNeverParted(drawn.first());
    await expectBroken(item.root.page(), drawn.nth(1), 'Cook');
    await expectNeverParted(drawn.nth(1));
    await expect(references(item.title)).toHaveText('Pitch the tent');
    await expect(references(chat.messageTexts)).toHaveText('Pitch the tent');
    await expectNeverParted(references(chat.messageTexts));
  });

  test('wraps inside a person’s message at the side panel’s least width, however long its first word: a link to nothing by its bare link, a thing by a name of one word', async ({
    page,
    people,
    projects,
    timeline,
    panel,
    chat,
    chats,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Narrow'), members: [me.handle!] });
    const firewood = await projects.place(id, { kind: 'notice', title: ONE_WORD, text: NOTICE });
    const { seq } = await projects.item(id, firewood);
    const nothing = linkTo(id, 'items/999-the-slug-of-an-item-that-was-never-placed-in-this-project');
    await chats.start(id, `See ${nothing} and ${linkTo(id, `items/${seq}`)} today.`);
    await page.setViewportSize({ width: 1200, height: 800 });
    await timeline.open(id);
    await panel.drag(300);
    await expect(panel.divider).toHaveAttribute('aria-valuenow', '320');

    const drawn = references(chat.messageTexts);
    await expect(drawn).toHaveText([nothing, ONE_WORD]);
    await expectBroken(page, drawn.first(), nothing);
    await expect(drawn.nth(1)).toHaveAttribute('data-named', 'true');
    for (const each of await drawn.all()) await expectHeldIn(each, panel.root);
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
    // Never read, it names nothing, so it is no broken link either.
    await expect(drawn.nth(1)).toHaveAttribute('data-broken', 'false');
  });

  test('to an item that comes later is a broken link by its words until it comes, then its name, the timeline kept live', async ({ people, projects, timeline }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Later'), members: [me.handle!] });
    const said = await projects.place(id, { kind: 'notice', title: 'Ahead', text: NOTICE });
    const { seq } = await projects.item(id, said);
    const ahead = await projects.place(id, { kind: 'notice', title: 'Ahead again', text: `Next comes ${linkTo(id, `items/${seq + 2}`)}.\n` });
    await timeline.open(id);
    const drawn = references(timeline.item(ahead).text);
    await expect(drawn).toHaveText([linkTo(id, `items/${seq + 2}`)]);
    await expect(drawn).toHaveAttribute('data-named', 'false');
    // Read, it names nothing yet at an item's address.
    await expect(drawn).toHaveAttribute('data-broken', 'true');

    await projects.place(id, { kind: 'notice', title: 'The stove', text: NOTICE });
    await expect(drawn).toHaveText(['The stove']);
    await expect(drawn).toHaveAttribute('data-broken', 'false');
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
    for (const each of await drawn.all()) {
      const lead = each.locator('.ref-lead');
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

  test('off a phone has its popover over a link that wraps at the left of its longest line, under its last line, never at its short first line’s start', async ({
    page,
    people,
    projects,
    timeline,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Wrap'), members: [me.handle!] });
    const tent = await projects.place(id, { kind: 'notice', title: TENT, text: NOTICE });
    const { seq } = await projects.item(id, tent);
    const said = await projects.place(id, {
      kind: 'notice',
      title: 'Ahead',
      text: `We talked it over by the fire until late, and the one thing left to settle is ${linkTo(id, `items/${seq}`)}.\n`,
    });
    await timeline.open(id);
    const drawn = references(timeline.item(said).text);
    await expect(drawn).toHaveText(TENT_CUT);
    // Its block narrowed till the link's first line holds its icon and first word alone, at that line's end.
    await drawn.evaluate((each) => {
      let block = each.parentElement!;
      while (getComputedStyle(block).display.startsWith('inline')) block = block.parentElement!;
      const lead = each.querySelector('.ref-lead')!;
      const words = lead.nextSibling as Text;
      const next = document.createRange();
      next.setStart(words, words.data.indexOf(' ') + 1);
      next.setEnd(words, words.data.indexOf(' ') + 2);
      for (let width = Math.floor(block.getBoundingClientRect().width); width >= 300; width -= 1) {
        block.style.width = `${width}px`;
        const [at, word] = [lead.getBoundingClientRect(), next.getBoundingClientRect()];
        if (word.top > at.top + at.height / 2) return;
      }
      throw new Error('No width leaves the link its icon and first word alone on its first line');
    });
    const pop = page.getByTestId('reference.popover');

    await drawn.hover();
    await expect(pop).toBeVisible();
    await expectUnder(drawn, pop);
    const { box, link, lines } = await placeOf(drawn, pop);
    expect(lines.length).toBeGreaterThan(1);
    expect(lines[0]!.left).toBeGreaterThan(link.left + 100);
    expect(box.x).toBeCloseTo(link.left, 0);
  });

  test('off a phone has its popover hidden by an Esc before what lies under it, the link keeping the focus, till it is focused or hovered anew; the next Esc closes the debrief it stands in', async ({
    page,
    people,
    projects,
    controller,
    timeline,
    debrief,
  }) => {
    const me = await people.signIn();
    const id = await projects.make({ name: makeUnique('Esc'), members: [me.handle!] });
    const work = await projects.startWork(id, { title: 'Surveying the camp', brief: 'Survey the camp.', cwd: '/work/Example' });
    await expect.poll(async () => (await projects.work(id, work)).state).toBe('running');
    const { id: environment } = await projects.environment(id, work);
    const { seq } = await projects.item(id, work);
    await projects.debrief(work, `It went well; ${linkTo(id, `items/${seq}`)} is done.\n`);
    await controller.finish(environment, 'claude-1');
    await expect.poll(async () => (await projects.item(id, work)).done?.cause).toBe('turn_ended');
    await timeline.open(id);
    await timeline.item(work).debrief.click();
    const drawn = references(debrief.text);
    await expect(drawn).toHaveText('Surveying the camp');
    const pop = page.getByTestId('reference.popover');

    // With the keyboard's focus.
    await drawn.focus();
    await page.keyboard.press('Shift+Tab');
    await page.keyboard.press('Tab');
    await expect(drawn).toBeFocused();
    await expect(pop).toBeVisible();
    await page.keyboard.press('Escape');
    await expect(pop).toHaveCount(0);
    await expect(drawn).not.toHaveAttribute('aria-describedby');
    await expect(debrief.overlay).toBeVisible();
    await expect(drawn).toBeFocused();
    // Focused anew, it shows again.
    await page.keyboard.press('Shift+Tab');
    await page.keyboard.press('Tab');
    await expect(drawn).toBeFocused();
    await expect(pop).toBeVisible();

    // Under the mouse, a move over the link once it is hidden leaves it hidden; hovered anew, it shows.
    await drawn.hover();
    await page.keyboard.press('Escape');
    await expect(pop).toHaveCount(0);
    const at = (await drawn.boundingBox())!;
    await page.mouse.move(at.x + 2, at.y + at.height / 2);
    await expect(pop).toHaveCount(0);
    await page.mouse.move(0, 0);
    await drawn.hover();
    await expect(pop).toBeVisible();
    await page.keyboard.press('Escape');
    await expect(pop).toHaveCount(0);
    await expect(debrief.overlay).toBeVisible();

    // The next Esc closes what lies under it.
    await page.keyboard.press('Escape');
    await expect(debrief.overlay).toHaveCount(0);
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

  test('wraps inside an item’s text, however long its first word: a link to nothing by its bare link, a thing by a name of one word', async ({ page, people, projects, timeline }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Narrow'), members: [me.handle!] });
    const firewood = await projects.place(id, { kind: 'notice', title: ONE_WORD, text: NOTICE });
    const { seq } = await projects.item(id, firewood);
    const nothing = linkTo(id, 'items/999-the-slug-of-an-item-that-was-never-placed-in-this-project');
    const said = await projects.place(id, { kind: 'notice', title: 'Ahead', text: `See ${nothing} and ${linkTo(id, `items/${seq}`)} today.\n` });
    await timeline.open(id);

    const text = timeline.item(said).text;
    const drawn = references(text);
    await expect(drawn).toHaveText([nothing, ONE_WORD]);
    await expectBroken(page, drawn.first(), nothing);
    await expect(drawn.nth(1)).toHaveAttribute('data-named', 'true');
    for (const each of await drawn.all()) await expectHeldIn(each, text);
  });
});
