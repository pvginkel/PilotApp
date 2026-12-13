/**
 * The link icon, Lucide's link, immediately left of every Discuss, the two a pair (F187): on an
 * item's head, a confirmation card, a block's head, a done line (tests/timeline/line-actions.spec.ts),
 * the line of an item Pilot is working on (tests/work/registered.spec.ts), a settled section's line,
 * a document's head, the project's documents' heads and an attachment's view, and a plan task's row
 * and a plan note, which gain Discuss with it, putting the task's or the note's link into the
 * composer (F187.1). Off a phone the pair shows on the thing's hover or keyboard focus, taking no
 * room on a head until then, left of every icon the head shows always, on a block's head left of
 * who answered and when, so that nothing moves; always in a document's head; on a step's row and a
 * note at the end of the title's first line, its room kept. On a phone it shows always, on the
 * timeline too, but on no done line, whose menu has *Copy link* beside *Discuss*
 * (tests/timeline/waits.spec.ts), and a session log's view has it
 * (tests/timeline/phone-items.spec.ts) (F187.2). A press copies the thing's full link, as plain text
 * and, as HTML, under the thing's name; its icon the check in the success green for 1.5 s, and a
 * toast; a copy the browser refuses, its permission to the clipboard denied, an error toast and no
 * check (F187.3).
 */

import type { Locator, Page } from '@playwright/test';
import { test, expect } from '../support/fixtures';
import { allowClipboard, copied, copiedHtml, expectCopied } from '../support/clipboard';
import { makeUnique } from '../support/helpers';
import { attachmentAddress } from '../support/page-objects/timeline-page';
import type { AttachedFile } from '../support/projects';

const DECISION = 'Which tent for the trip?\n\n```decision id=D1\noptions:\n  - Dome\n  - Tunnel\n```\n';
const ACTION = 'Plug the lamp in.\n\n```action id=A1\n```\n';
const CONFIRM = 'The tag is cut.\n\n```decision id=C1\ntype: confirmation\nproposal: Push the release\nbecause: auto-pilot-off\n```\n';
const AT = 'at: 2026-10-20T10:00:00Z';
// A section Pilot settled, a question answered by a person, and one open.
const PACKING = [
  'What we take.\n',
  `## Which stove?\n\n\`\`\`decision id=D1\noptions:\n  - Gas\n  - Spirit\nanswer: Gas\nby: agent\n${AT}\n\`\`\`\n`,
  '## How many pegs?\n\n```question id=Q1\n```\n',
  '## Which rope?\n\n```question id=Q2\n```\n',
].join('\n');
const NOTES: AttachedFile = { title: 'Tent notes', filename: 'tent-notes.md', content_type: 'text/markdown', content: '# Tents\n\nThe dome is lighter.\n' };
const PHONE = { width: 390, height: 844 };

const note = (id: string, summary: string) => ({ id, summary, content: `Why ${summary.toLowerCase()}.` });
const TASKS = [
  { id: 't1', title: 'Pitch the tent by the lake before the storm comes in over the hills', status: 'done' as const, notes: [] },
  { id: 't2', title: 'Cook', status: 'in_progress' as const, notes: [note('n1', 'Pegs')] },
];

const box = async (locator: Locator) => (await locator.boundingBox())!;
/** The mouse off every item, on the top bar. */
const away = (page: Page) => page.mouse.move(1, 1);
/** The opacity of the pair a button of it stands in. */
const opacity = (button: Locator) => button.evaluate((element) => getComputedStyle(element.closest('.pair')!).opacity);

/** The left button's box touches the right one's: no gap stands between them. */
async function touching(left: Locator, right: Locator): Promise<void> {
  const [a, b] = await Promise.all([box(left), box(right)]);
  expect(Math.abs(a.x + a.width - b.x)).toBeLessThan(1);
  expect(a.y).toBeCloseTo(b.y, 0);
}

test.describe('The pair', () => {
  test('stands immediately left of Discuss on an item’s head, a confirmation card and a block’s head, off a phone on the thing’s hover or keyboard focus, taking no room until then, left of what the head shows always and of who answered, neither moving', async ({
    page,
    people,
    projects,
    timeline,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Pair'), members: [me.handle!] });
    const action = await projects.place(id, { kind: 'action', title: 'Light the hall', text: ACTION });
    const confirmation = await projects.place(id, { kind: 'confirmation', title: 'Ship 1.2?', text: CONFIRM });
    const packing = await projects.place(id, { kind: 'document', title: 'Packing', text: PACKING });
    await projects.answer(packing, 'Q1', 'Twelve');
    await timeline.open(id);

    // An action's head: its copy shown always, the pair left of it under the mouse.
    const item = timeline.item(action);
    await item.head.scrollIntoViewIfNeeded();
    await away(page);
    for (const button of [item.link, item.discuss]) await expect(button).toBeHidden();
    await expect(item.copy).toBeVisible();
    const copy = await box(item.copy);
    await item.head.hover();
    for (const button of [item.link, item.discuss]) await expect(button).toBeVisible();
    await expect(item.link).toHaveAttribute('title', 'Copy the link');
    await expect(item.link).toHaveAccessibleName('Copy the link');
    await expect(item.link.locator('svg')).toHaveClass(/\blucide-link\b/);
    await touching(item.link, item.discuss);
    await touching(item.discuss, item.copy);
    expect(await box(item.copy)).toEqual(copy);

    // From the keyboard: the focus in the item shows them, and Tab goes on to them.
    await away(page);
    await item.kind.focus();
    await expect(item.link).toBeVisible();
    await page.keyboard.press('Tab');
    await expect(item.link).toBeFocused();
    await page.keyboard.press('Tab');
    await expect(item.discuss).toBeFocused();
    await item.discuss.blur();

    const card = timeline.item(confirmation);
    await away(page);
    await expect(card.link).toBeHidden();
    await card.head.hover();
    await touching(card.link, card.discuss);
    const [head, discuss] = await Promise.all([box(card.head), box(card.discuss)]);
    expect(discuss.x + discuss.width).toBeCloseTo(head.x + head.width, 0);

    // A block's: left of who answered and when, which stays where it stands; the item's hover shows the item's alone.
    const document = timeline.item(packing);
    const answered = document.blockAt('Q1');
    /** Who answered and when, from the block's head's top left: the page may scroll between. */
    const whoIn = async () => {
      const [head, who] = await Promise.all([box(answered.head), box(answered.who)]);
      return { x: who.x - head.x, y: who.y - head.y };
    };
    await away(page);
    const who = await whoIn();
    await document.head.hover();
    await expect(document.link).toBeVisible();
    await expect(answered.link).toBeHidden();
    await answered.head.hover();
    for (const button of [answered.link, answered.discuss]) await expect(button).toBeVisible();
    await touching(answered.link, answered.discuss);
    const [discussed, whoBox] = await Promise.all([box(answered.discuss), box(answered.who)]);
    expect(discussed.x + discussed.width).toBeLessThanOrEqual(whoBox.x);
    expect(await whoIn()).toEqual(who);
    await expect(document.blockAt('Q2').link).toBeHidden();
  });

  test('stands at a settled section’s line’s end, off a phone on its hover or keyboard focus, and its Discuss puts the block’s link into the composer', async ({
    page,
    people,
    projects,
    timeline,
    chat,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Settled'), members: [me.handle!] });
    const packing = await projects.place(id, { kind: 'document', title: 'Packing', text: PACKING });
    const { link } = await projects.item(id, packing);
    await timeline.open(id);
    const stove = timeline.item(packing).settledLine('D1');

    await away(page);
    for (const button of [stove.link, stove.discuss]) await expect(button).toBeHidden();
    await stove.root.hover();
    await touching(stove.link, stove.discuss);
    const [line, discuss] = await Promise.all([box(stove.row), box(stove.discuss)]);
    expect(discuss.x + discuss.width).toBeLessThanOrEqual(line.x + line.width);
    expect(discuss.y).toBeLessThan(line.y + line.height / 2);
    await expect(stove.link).toHaveAttribute('data-link', `${link}/blocks/D1-which-stove`);

    await away(page);
    await stove.root.focus();
    await expect(stove.link).toBeVisible();
    await page.keyboard.press('Tab');
    await expect(stove.link).toBeFocused();
    await page.keyboard.press('Tab');
    await expect(stove.discuss).toBeFocused();
    await page.keyboard.press('Enter');
    await expect(chat.chips).toHaveAttribute('data-link', `${link}/blocks/D1-which-stove`);
    await expect(chat.chipLabels).toHaveText('Which stove?');
  });

  test('stands always in a document’s head after its copy, in the project’s documents’ heads and in an attachment’s view, each carrying its own link', async ({
    page,
    people,
    projects,
    overlay,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Heads'), members: [me.handle!] });
    const packing = await projects.place(id, { kind: 'document', title: 'Packing', text: PACKING });
    const [attachment] = await projects.attach(packing, [NOTES]);
    await projects.saveProjectDocument(id, 'handbook', '# Handbook\n\nWe camp by the lake.\n');
    const { link, attachments } = await projects.item(id, packing);

    await overlay.open(id, packing);
    await away(page);
    for (const button of [overlay.copy, overlay.link, overlay.discuss]) await expect(button).toBeVisible();
    await touching(overlay.copy, overlay.link);
    await touching(overlay.link, overlay.discuss);
    await expect(overlay.link).toHaveAttribute('data-link', link);

    await overlay.openProjectDocument(id, 'handbook');
    await touching(overlay.link, overlay.discuss);
    await expect(overlay.link).toHaveAttribute('data-link', /\/projects\/[^/]+\/handbook$/);

    await page.goto(attachmentAddress(id, packing, attachment!));
    await expect(overlay.title).toHaveText('Tent notes');
    await touching(overlay.link, overlay.discuss);
    await expect(overlay.link).toHaveAttribute('data-link', attachments[0]!.link);
  });

  test('stands on a plan task’s row and a plan note at the end of the title’s first line, shown under the mouse, its room kept, and its Discuss puts the task’s or the note’s link into the composer', async ({
    page,
    people,
    projects,
    timeline,
    projectHead,
    chat,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Plan'), members: [me.handle!], tasks: TASKS, notes: [note('n2', 'Weather')] });
    const { tasks, notes } = await projects.head(id);
    await timeline.open(id);

    await projectHead.step.click();
    const pitch = projectHead.planStep(TASKS[0]!.title);
    const cook = projectHead.planStep('Cook');
    await away(page);
    for (const button of [pitch.link, pitch.discuss]) expect(await opacity(button)).toBe('0');
    // The room is kept: the title wraps the same with the pair shown.
    const title = await box(pitch.root.getByTestId('project.plan.step.title'));
    await pitch.root.hover();
    for (const button of [pitch.link, pitch.discuss]) expect(await opacity(button)).toBe('1');
    expect(await box(pitch.root.getByTestId('project.plan.step.title'))).toEqual(title);
    await touching(pitch.link, pitch.discuss);
    const discuss = await box(pitch.discuss);
    expect(discuss.y + discuss.height / 2).toBeLessThan(title.y + title.height / 2);
    expect(discuss.x + discuss.width).toBeLessThanOrEqual(title.x + title.width + 1);
    await expect(pitch.link).toHaveAttribute('data-link', tasks[0]!.link);
    await pitch.discuss.click();
    await expect(chat.chips).toHaveAttribute('data-link', tasks[0]!.link);
    await expect(chat.chipLabels).toHaveText('Pitch the tent by the lake before the st…');

    // A step's note: its own pair under the mouse, the step's hidden meanwhile.
    await cook.notesButton.click();
    const pegs = cook.notes.getByTestId('project.plan.step.notes.note');
    const pegsLink = pegs.getByTestId('project.plan.step.notes.note.link');
    const pegsDiscuss = pegs.getByTestId('project.plan.step.notes.note.discuss');
    await pegs.hover();
    expect(await opacity(pegsLink)).toBe('1');
    expect(await opacity(cook.link)).toBe('0');
    await touching(pegsLink, pegsDiscuss);
    await expect(pegsLink).toHaveAttribute('data-link', tasks[1]!.notes[0]!.link);
    await pegsDiscuss.click();
    await expect(chat.chips.first()).toHaveAttribute('data-link', tasks[1]!.notes[0]!.link);
    await expect(chat.chipLabels.first()).toHaveText('Pegs');

    // The plan's own note, in the head's notes, the plan closed first.
    await projectHead.step.click();
    await expect(projectHead.plan).toBeHidden();
    await projectHead.notesButton.click();
    const weather = projectHead.notes.getByTestId('project.notes.list.note');
    await weather.hover();
    await expect(weather.getByTestId('project.notes.list.note.link')).toHaveAttribute('data-link', notes[0]!.link);
    await weather.getByTestId('project.notes.list.note.discuss').click();
    await expect(chat.chips.first()).toHaveAttribute('data-link', notes[0]!.link);
  });
});

test.describe('A press on the link icon', () => {
  test('copies the thing’s full link as plain text and, as HTML, under the thing’s name; the icon is the check in the success green for 1.5 s, and a toast says the link was copied', async ({
    context,
    page,
    people,
    projects,
    timeline,
  }) => {
    await allowClipboard(context);
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Press'), members: [me.handle!] });
    const decision = await projects.place(id, { kind: 'decision', title: 'Which tent?', text: DECISION });
    const packing = await projects.place(id, { kind: 'document', title: 'Packing', text: PACKING });
    const { link } = await projects.item(id, decision);
    expect(link).toMatch(/\/items\/\d+-which-tent$/);
    await timeline.open(id);
    const item = timeline.item(decision);

    await item.head.hover();
    // How long the check stands, from the button's own state.
    await item.link.evaluate((button) => {
      const times: number[] = [];
      new MutationObserver(() => times.push(performance.now())).observe(button, { attributeFilter: ['data-copy-state'] });
      (window as unknown as { checked: number[] }).checked = times;
    });
    await item.link.click();
    await expectCopied(page, item.link, 'Link copied');
    expect(await copied(page)).toBe(link);
    expect(await copiedHtml(page)).toContain(`<a href="${link}">Which tent?</a>`);
    await expect(item.link).toHaveAttribute('data-copy-state', 'idle');
    await expect(item.link.locator('svg')).toHaveClass(/\blucide-link\b/);
    const [shown, gone] = await page.evaluate(() => (window as unknown as { checked: number[] }).checked);
    expect(gone! - shown!).toBeGreaterThan(1200);
    expect(gone! - shown!).toBeLessThan(2500);

    // A block's link, under its section's heading.
    const block = timeline.item(packing).blockAt('Q1');
    await block.head.hover();
    await block.link.click();
    await expectCopied(page, block.link, 'Link copied');
    const { link: document } = await projects.item(id, packing);
    expect(await copied(page)).toBe(`${document}/blocks/Q1-how-many-pegs`);
    expect(await copiedHtml(page)).toContain(`<a href="${document}/blocks/Q1-how-many-pegs">How many pegs?</a>`);
  });

  test('refused by the browser, the page given no permission to the clipboard, shows an error toast and no check', async ({ page, people, projects, timeline }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Refused'), members: [me.handle!] });
    const decision = await projects.place(id, { kind: 'decision', title: 'Which tent?', text: DECISION });
    await timeline.open(id);
    const item = timeline.item(decision);

    await item.head.hover();
    await item.link.click();
    const toast = page.getByTestId('app-shell.toast.item');
    await expect(toast).toContainText('The browser refused to copy the link');
    await expect(toast).toHaveAttribute('data-toast-type', 'error');
    await expect(item.link).toHaveAttribute('data-copy-state', 'idle');
    await expect(item.link.locator('svg')).toHaveClass(/\blucide-link\b/);
  });
});

test.describe('On a phone', () => {
  test.use({ viewport: PHONE, hasTouch: true });

  test('the pair shows always on an open item’s head, a block’s head, a settled section’s line and the Plan tab’s steps and notes, standing in one column there; a done line has none', async ({
    people,
    projects,
    timeline,
    phoneTabs,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Phone'), members: [me.handle!], tasks: TASKS });
    const packing = await projects.place(id, { kind: 'document', title: 'Packing', text: PACKING });
    const notice = await projects.place(id, { kind: 'notice', title: 'Storm tonight', text: 'Tie the tent down.\n' });
    await timeline.open(id);

    const document = timeline.item(packing);
    for (const button of [document.link, document.discuss, document.blockAt('Q1').link, document.settledLine('D1').link]) await expect(button).toBeVisible();
    await touching(document.link, document.discuss);

    await timeline.item(notice).read.tap();
    await expect(timeline.item(notice).line).toBeVisible();
    await expect(timeline.item(notice).lineLink).toHaveCount(0);

    await phoneTabs.tab('plan').tap();
    const pitch = phoneTabs.planStep(TASKS[0]!.title);
    const cook = phoneTabs.planStep('Cook');
    for (const button of [pitch.link, cook.link]) expect(await opacity(button)).toBe('1');
    expect((await box(pitch.link)).x).toBeCloseTo((await box(cook.link)).x, 0);
    await cook.notesButton.tap();
    expect(await opacity(cook.notes.getByTestId('project.plan.step.notes.note.link'))).toBe('1');
  });
});
