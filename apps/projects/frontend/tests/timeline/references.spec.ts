/**
 * A link of Pilot's own in the page's texts (F186): the server reads what it names, a thing of its
 * project or of another's, and every text that carries one draws the thing's name, a done line's
 * title and a block's option line, inside a control, as a span that lands, the steps button's name as
 * the name alone (→ D182); a link to what is gone, or to nothing, is a broken link (F186.5); an
 * address of the app's that names no thing stays as written, and so does a link longer than the
 * server's read takes, which fails no other's. A block of the same document, `[D2](#D2)`, is the
 * block's (F186.6). A press lands on the thing in the page (F185.6); one to an item that comes later
 * takes its name as it comes. How a link is drawn, by its icon and its colour, how it wraps and its
 * popover (F186.3, F186.4) are src/components/shared/reference.browser.test.tsx's, and
 * reference.touch.test.tsx's on a phone; when its words are its thing's name, and the link a reply
 * that streams in ends on, src/lib/permalinks.test.ts's.
 */

import type { Locator } from '@playwright/test';
import { test, expect } from '../support/fixtures';
import { holdFlashes } from '../support/flash';
import { makeUnique } from '../support/helpers';
import { conversationAddress } from '../support/page-objects/conversation-page';
import { debriefAddress } from '../support/page-objects/debrief-page';
import { sessionLogAddress } from '../support/page-objects/session-log-page';
import { projectAddress } from '../support/projects';

const NOTICE = 'A notice.\n';
const ACTION = '```action id=A1\n```\n';
const TENT = 'Which tent we take to the lake this summer, the light dome or the roomy tunnel with its porch and vents';
const FIREWOOD = 'Firewood for the whole week by the lake, split and stacked';
/** TENT as a link to it is drawn, cut at 80. */
const TENT_CUT = 'Which tent we take to the lake this summer, the light dome or the roomy tunnel w…';
const FONT = 'We need a font.\n\n## Which font?\n\n```decision id=D2\noptions:\n  - Serif\n  - Sans\n```\n\nAs [D2](#D2) asks, and [the font question](#D2) too.\n';

/** The page's address, which the stage's links are on. */
const origin = () => new URL(process.env.FRONTEND_URL!).origin;

/** The link of the project `id`'s thing at `path`, as text writes it. */
const linkTo = (id: string, path: string) => `${origin()}${projectAddress(id)}/${path}`;

const references = (root: Locator) => root.getByTestId('reference');

test.describe('A link of Pilot’s own', () => {
  test('in an item’s text and title is the name of the thing the server reads in it, another project’s too, its popover from the same read; a removed task’s and a link to nothing are broken links; an address that names no thing stays as written, and so does a link too long for the read, which fails no other’s; a press lands', { tag: ['@core', '@wire'] }, async ({
    page,
    people,
    projects,
    timeline,
    projectHead,
  }) => {
    const me = await people.signIn();
    const otherName = makeUnique('Wood');
    const other = await projects.makeWithSession({ name: otherName, members: [me.handle!] });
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
    // A session's log, its debrief and a conversation name no thing of the record's, and open in the page.
    const session = crypto.randomUUID();
    const pages = [sessionLogAddress(id, session), debriefAddress(id, session), conversationAddress(id, crypto.randomUUID())].map((address) => `${origin()}${address}`);
    const long = `${origin()}${projectAddress(id)}#dash/${'x'.repeat(2100)}`;
    const words = [
      `Read ${linkTo(id, `items/${seq}`)} (and ${linkTo(other, `items/${woodSeq}`)}).`,
      `Not ${linkTo(id, 'plan/t2')} nor ${linkTo(id, 'items/999')}.`,
      `See ${pages.join(', ')}.`,
      `And ${long}`,
    ].join('\n\n');
    const said = await projects.place(id, { kind: 'notice', title: `Before the rain (${linkTo(id, `items/${seq}`)})`, text: words });
    await timeline.open(id);
    const item = timeline.item(said);

    const drawn = references(item.text);
    await expect(drawn).toHaveText([TENT_CUT, FIREWOOD, 'Cook', linkTo(id, 'items/999'), ...pages, long]);
    for (const index of [0, 1]) await expect(drawn.nth(index)).toHaveAttribute('data-named', 'true');
    for (const index of [2, 3]) await expect(drawn.nth(index)).toHaveAttribute('data-broken', 'true');
    for (const index of [4, 5, 6, 7]) {
      await expect(drawn.nth(index)).toHaveAttribute('data-named', 'false');
      await expect(drawn.nth(index)).toHaveAttribute('data-broken', 'false');
    }
    await expect(item.title).toHaveText(`Before the rain (${TENT_CUT})`);
    await expect(references(item.title)).toHaveText(TENT_CUT);

    await drawn.nth(1).hover();
    const popover = page.getByTestId('reference.popover');
    await expect(popover.getByTestId('reference.popover.project')).toHaveText(otherName);
    await expect(popover.getByTestId('reference.popover.title')).toHaveText(FIREWOOD);
    await expect(popover.getByTestId('reference.popover.text')).toHaveText('A notice.');

    await holdFlashes(page);
    await drawn.first().click();
    await expect(timeline.item(tent).root).toHaveClass(/\bflash\b/);
    await expect(page).toHaveURL(await projects.linkAt(`${projectAddress(id)}/items/${seq}`));

    await drawn.nth(2).click();
    await expect(projectHead.plan).toBeVisible();
    const toast = page.getByTestId('app-shell.toast.item');
    await expect(toast).toHaveText(/That task is no longer in the plan/);
    await expect(toast).toHaveAttribute('data-toast-type', 'error');
    await page.keyboard.press('Escape');

    await drawn.nth(1).click();
    await expect(timeline.item(firewood).root).toHaveClass(/\bflash\b/);
    await expect(page).toHaveURL(await projects.linkAt(`${projectAddress(other)}/items/${woodSeq}`));
  });

  test('is the thing’s name wherever it stands: a done line’s title, the steps button’s name, where it is no link, a step of the plan and the plan’s own notes, a block’s option line and a proposal, a document’s prose, the handbook and the project document', { tag: '@wire' }, async ({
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
      tasks: [{ id: 't1', title: `Settle ${link}`, status: 'in_progress', notes: [] }],
      notes: [{ id: 'n1', summary: `Mind ${link}`, content: `Before ${link}.` }],
    });
    const done = await projects.place(id, { kind: 'action', title: `Pack for ${link}`, text: ACTION });
    await projects.markDone(done, 'A1', 'Packed');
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

    // A done line's title and a block's option line hold it inside a control, a span with the link's role.
    for (const nested of [references(timeline.item(done).lineTitle), references(timeline.item(decision).block.options)]) {
      await expect(nested).toHaveText(TENT_CUT);
      await expect(nested).toHaveAttribute('role', 'link');
    }
    await expect(references(timeline.item(confirmation).confirm.proposal)).toHaveText(TENT_CUT);
    await expect(projectHead.step).toContainText(`Settle ${TENT_CUT}`);
    await expect(references(projectHead.step)).toHaveCount(0);
    await projectHead.step.click();
    await expect(references(projectHead.planSteps)).toHaveText(TENT_CUT);
    await page.keyboard.press('Escape');
    await projectHead.notesButton.click();
    await expect(references(projectHead.notes)).toHaveText([TENT_CUT, TENT_CUT]);
    await page.keyboard.press('Escape');

    await overlay.open(id, document);
    await expect(references(overlay.root)).toHaveText(TENT_CUT);
    await overlay.openProjectDocument(id, 'handbook');
    await expect(references(overlay.root)).toHaveText(TENT_CUT);
    await overlay.openProjectDocument(id, 'draft');
    await expect(references(overlay.root)).toHaveText(TENT_CUT);
  });

  test('to a block of the same document, `[D2](#D2)`, is the block’s name where its words are its id, other words kept: on the timeline, in a document’s tab, the project document and the draft', { tag: '@wire' }, async ({
    people,
    projects,
    timeline,
    overlay,
    projectHead,
    panel,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Fonts'), members: [me.handle!] });
    const font = await projects.place(id, { kind: 'document', title: 'The font', text: FONT });
    await timeline.open(id);
    await expect(references(timeline.item(font).root)).toHaveText(['Which font?', 'the font question']);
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

  test('to an item that comes later is a broken link by its words until it comes, then its name, the timeline kept live', { tag: '@live' }, async ({ people, projects, timeline }) => {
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
});
