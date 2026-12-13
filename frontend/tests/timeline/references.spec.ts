/**
 * A link of Pilot's own drawn as the thing's name (F186): in an item's text and its title, in a
 * chat's reply, and inside a control. Its words are the thing's name where they are the link
 * itself or an id alone, any other words kept, cut by the app at 40 characters, at 80 in a chat
 * message with the thing's icon before them, never parted from their first word (F186.3). A link
 * to another project's thing is drawn the same way; one to what is gone or to nothing stays as
 * written. A block of the same document, `[D2](#D2)`, is drawn as the block's name (F186.6). A press
 * lands on the thing in the page (F185.6), and any other link opens in a new tab. Nothing from
 * outside Pilot becomes a link (F186.7). A done line's title holds it as a span that lands; the
 * steps button's name holds the name alone (→ D182). While a reply streams, the link it ends on is
 * its words until it is whole (F40.4).
 */

import type { Locator, Page } from '@playwright/test';
import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';
import { projectAddress } from '../support/projects';

const NOTICE = 'A notice.\n';
const ACTION = '```action id=A1\n```\n';
const TENT = 'Which tent we take to the lake this summer, the light dome or the roomy tunnel with its porch and vents';
const FIREWOOD = 'Firewood for the whole week by the lake, split and stacked';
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

/** The colour the theme gives a link. */
async function linkColour(page: Page): Promise<string> {
  return page.evaluate(() => {
    const probe = document.createElement('span');
    probe.style.color = 'hsl(var(--link))';
    document.body.append(probe);
    const colour = getComputedStyle(probe).color;
    probe.remove();
    return colour;
  });
}

const references = (root: Locator) => root.getByTestId('reference');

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
    await expect(drawn.first()).toHaveCSS('color', await linkColour(page));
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

  test('in a chat’s reply is the thing’s icon and name, cut at 80; while the reply streams, the link it ends on is its words until whole', async ({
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
  });
});
