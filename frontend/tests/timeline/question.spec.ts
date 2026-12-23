/**
 * A question answered inline (F20): the growing field (F115), "Your answer" or "Default: …", and
 * Send, Enter breaking the line and Ctrl+Enter sending (F110), what was typed kept in the browser
 * until sent (F133), its window whole lines once it scrolls and its height its text's again when
 * its width changes; the answer boxed (F20.2) and saved as given, the item's done (F32.1, F32.3);
 * done, its answer with no chevron, which would open to nothing more (F31.2); and either person
 * answering one meant for the other (F107.1).
 */

import { test, expect } from '../support/fixtures';
import { windowOf } from '../support/fields';
import { makeUnique } from '../support/helpers';
import { slowNetwork } from '../support/network';

const ZONE = 'Europe/Amsterdam';
test.use({ timezoneId: ZONE });
const clock = (at: string) => new Intl.DateTimeFormat('en-GB', { hour: '2-digit', minute: '2-digit', timeZone: ZONE }).format(new Date(at));

const ASK = 'Where do we pitch?';
const QUESTION = `${ASK}\n\n\`\`\`question id=Q1\n\`\`\`\n`;
const DEFAULTED = '```question id=Q1\ndefault: Lake Garda\n```\n';
const PILOTS = '```question id=Q1\nanswer: Lake Garda\nby: agent\nat: 2026-10-20T09:00:00Z\nnote: The closest one.\n```\n';
const UNSENT_KEY = 'pilot.unsent';

test.describe('A question', () => {
  test('is a field, “Your answer”, and Send, held until something is typed; Enter breaks the line and Ctrl+Enter sends it as typed', { tag: '@core' }, async ({
    people,
    projects,
    timeline,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Question'), members: [me.handle!] });
    const question = await projects.place(id, { kind: 'question', title: 'Which lake?', text: QUESTION });
    await timeline.open(id);
    const item = timeline.item(question);
    const { block } = item;

    await expect(item.kind).toHaveText('Question');
    await expect(item.text).toHaveText(ASK);
    await expect(block.head).toHaveCount(0);
    await expect(block.answerField).toHaveAttribute('placeholder', 'Your answer');
    await expect(block.answerSend).toHaveText('Send');
    await expect(block.answerSend).toBeDisabled();
    await expect(block.other).toHaveCount(0);

    await block.answerField.pressSequentially('Lake Como,');
    await block.answerField.press('Enter');
    await block.answerField.pressSequentially('the north shore.');
    await expect(block.answerField).toHaveValue('Lake Como,\nthe north shore.');
    await expect(block.answerSend).toBeEnabled();
    await expect(item.root).toHaveAttribute('data-state', 'open');

    await block.answerField.press('Control+Enter');
    await expect(item.root).toHaveAttribute('data-state', 'done');
    await expect(item.said).toHaveText('Lake Como, the north shore.');
    expect(await projects.block(id, question)).toMatchObject({
      answer: 'Lake Como,\nthe north shore.',
      note: null,
      via: 'app',
      by: { kind: 'person', handle: me.handle },
    });
  });

  test('reads “Default: …” from its default, which Send gives while the field is empty', async ({ people, projects, timeline }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Default'), members: [me.handle!] });
    const question = await projects.place(id, { kind: 'question', title: 'Which lake?', text: DEFAULTED });
    await timeline.open(id);
    const item = timeline.item(question);

    await expect(item.block.answerField).toHaveAttribute('placeholder', 'Default: Lake Garda');
    await expect(item.block.answerField).toHaveValue('');
    await expect(item.block.answerSend).toBeEnabled();
    await item.block.answerSend.click();
    await expect(item.said).toHaveText('Lake Garda');
    expect((await projects.block(id, question)).answer).toBe('Lake Garda');
  });

  test('boxes the answer from Send until its done line draws', async ({ page, people, projects, timeline }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Boxed'), members: [me.handle!] });
    const question = await projects.place(id, { kind: 'question', title: 'Which lake?', text: QUESTION });
    await timeline.open(id);
    const item = timeline.item(question);
    const { block } = item;

    await block.answerField.fill('Lake Como');
    const restore = await slowNetwork(page, 1_000);
    await block.answerSend.click();
    await expect(block.answerField).toHaveCount(0);
    await expect(block.said.locator('.said')).toHaveText('Lake Como');
    await expect(block.said.locator('.said')).toHaveClass(/\bboxed\b/);
    await restore();

    await expect(item.root).toHaveAttribute('data-state', 'done');
    await expect(item.said).toHaveText('Lake Como');
  });

  test('keeps what was typed after a reload, until Send sends it', async ({ page, people, projects, timeline }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Kept'), members: [me.handle!] });
    const question = await projects.place(id, { kind: 'question', title: 'Which lake?', text: QUESTION });
    await timeline.open(id);
    const item = timeline.item(question);
    const kept = () => page.evaluate((key) => JSON.parse(localStorage.getItem(key) ?? '{}') as Record<string, string>, UNSENT_KEY);

    await item.block.answerField.fill('Lake Como');
    expect(await kept()).toMatchObject({ [`${question}/Q1/answer`]: 'Lake Como' });
    await timeline.open(id);
    await expect(item.block.answerField).toHaveValue('Lake Como');

    await item.block.answerSend.click();
    await expect(item.said).toHaveText('Lake Como');
    expect(await kept()).not.toHaveProperty(`${question}/Q1/answer`);
  });

  test('grows its field from one line with what is typed, Send level with its foot', async ({ people, projects, timeline }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Grows'), members: [me.handle!] });
    const question = await projects.place(id, { kind: 'question', title: 'Which lake?', text: QUESTION });
    await timeline.open(id);
    const { block } = timeline.item(question);

    const height = () => block.answerField.evaluate((field: HTMLTextAreaElement) => field.offsetHeight);
    const line = await block.answerField.evaluate((field) => parseFloat(getComputedStyle(field).lineHeight));
    const rest = await height();
    await block.answerField.fill('One\nTwo\nThree');
    expect(await height()).toBeCloseTo(rest + 2 * line, 0);

    const field = (await block.answerField.boundingBox())!;
    const send = (await block.answerSend.boundingBox())!;
    expect(send.y + send.height).toBeCloseTo(field.y + field.height, 0);
  });

  test('shows whole lines once it scrolls past eight: its window eight lines tall, the lines typed past it leaving none cut at its top', async ({
    people,
    projects,
    timeline,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Whole lines'), members: [me.handle!] });
    const question = await projects.place(id, { kind: 'question', title: 'Which lake?', text: QUESTION });
    await timeline.open(id);
    const { block } = timeline.item(question);

    await block.answerField.pressSequentially(Array.from({ length: 10 }, () => 'A').join('\n'));
    const window = await block.answerField.evaluate(windowOf);
    expect(window.height).toBe(8 * window.line);
    expect(window.top).toBeGreaterThan(window.line);
    // The caret's text is brought into view, not its line's leading: the window's top lies within
    // the leading between two lines of text, cutting none.
    expect(window.cut).toBeLessThanOrEqual(window.leading);
  });

  test('sizes its field again when its width changes, as the panel beside it widens, its wrapped lines never cut off', async ({
    people,
    projects,
    timeline,
    panel,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Narrowed'), members: [me.handle!] });
    const question = await projects.place(id, { kind: 'question', title: 'Which lake?', text: QUESTION });
    await timeline.open(id);
    const { block } = timeline.item(question);
    const lines = () =>
      block.answerField.evaluate((field: HTMLTextAreaElement) => ({
        width: field.offsetWidth,
        shown: Math.round(field.clientHeight / parseFloat(getComputedStyle(field).lineHeight)),
        cut: field.scrollHeight - field.clientHeight,
      }));

    await panel.drag(300);
    await block.answerField.fill('The lake with the shortest drive of the three, a shop at the gate and room for the van. '.repeat(2).trim());
    const wide = await lines();
    expect(wide.cut).toBe(0);
    await panel.drag(-300);
    await expect.poll(lines).toMatchObject({ cut: 0 });
    const narrow = await lines();
    expect(narrow.width).toBeLessThan(wide.width);
    expect(narrow.shown).toBeGreaterThan(wide.shown);
  });

  test('sizes its field again when the window is made narrower and when a phone is turned, its wrapped lines never cut off and no line left empty under them', async ({
    page,
    people,
    projects,
    timeline,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Turned'), members: [me.handle!] });
    const question = await projects.place(id, { kind: 'question', title: 'Which lake?', text: QUESTION });
    await timeline.open(id);
    const { block } = timeline.item(question);
    const lines = () =>
      block.answerField.evaluate((field: HTMLTextAreaElement) => {
        const style = getComputedStyle(field);
        const line = parseFloat(style.lineHeight);
        const text = field.clientHeight - parseFloat(style.paddingTop) - parseFloat(style.paddingBottom);
        const cut = field.scrollHeight - field.clientHeight;
        // The height its text takes, read as the field reads it to size itself, its own put back
        // before anything is drawn.
        const height = field.style.height;
        field.style.height = 'auto';
        const needed = field.scrollHeight;
        field.style.height = height;
        return { width: field.offsetWidth, shown: Math.round(text / line), cut, empty: Math.round((field.clientHeight - needed) / line) };
      });
    /**
     * The field once it is `narrower` or wider than `than` and holds its lines whole, none empty
     * under them: a field made wider keeps its height until the next frame sizes it.
     */
    const sized = async (narrower: boolean, than: { width: number }) => {
      await expect.poll(async () => Math.sign((await lines()).width - than.width)).toBe(narrower ? -1 : 1);
      await expect.poll(lines).toMatchObject({ cut: 0, empty: 0 });
      return lines();
    };

    // A window made narrower, at the widths that leave the panel out: a phone's, under 744 px.
    const { height } = page.viewportSize()!;
    await page.setViewportSize({ width: 700, height });
    await block.answerField.fill('The lake with the shortest drive of the three, a shop at the gate, room for the van and a pier.');
    const wide = await lines();
    expect(wide.cut).toBe(0);
    await page.setViewportSize({ width: 560, height });
    const narrow = await sized(true, wide);
    expect(narrow.shown).toBeGreaterThan(wide.shown);

    // A phone lying on its side, turned upright and back.
    await page.setViewportSize({ width: 844, height: 390 });
    const lying = await sized(false, narrow);
    expect(lying.shown).toBeLessThan(narrow.shown);
    await page.setViewportSize({ width: 390, height: 844 });
    const upright = await sized(true, lying);
    expect(upright.shown).toBeGreaterThan(lying.shown);
    await page.setViewportSize({ width: 844, height: 390 });
    expect(await sized(false, upright)).toEqual(lying);
  });

  test('answered by Pilot reads boxed and closed, and opens to the field holding it, for the person’s answer to replace', async ({
    people,
    projects,
    timeline,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Pilot’s'), members: [me.handle!] });
    const question = await projects.place(id, { kind: 'question', title: 'Which lake?', text: PILOTS });
    await timeline.open(id);
    const item = timeline.item(question);
    const { block } = item;

    await expect(item.root).toHaveAttribute('data-state', 'open');
    await expect(block.kind).toHaveText('Question');
    await expect(block.answered).toHaveText('Answered');
    await expect(block.time).toHaveText(clock('2026-10-20T09:00:00Z'));
    await expect(block.who.locator('.avatar')).toHaveAttribute('title', 'Pilot');
    await expect(block.said.locator('.said')).toHaveText('Lake Garda');
    await expect(block.said.locator('.said')).toHaveClass(/\bboxed\b/);
    await expect(block.note).toHaveText('The closest one.');
    await expect(block.answerField).toHaveCount(0);
    // Its chevron says what a press shows, closed and open, by its name and its tooltip.
    await expect(block.toggle).toHaveAttribute('aria-expanded', 'false');
    await expect(block.toggle).toHaveAccessibleName('Show expansion list');
    await expect(block.toggle).toHaveAttribute('title', 'Show expansion list');

    await block.toggle.click();
    await expect(block.toggle).toHaveAttribute('aria-expanded', 'true');
    await expect(block.toggle).toHaveAccessibleName('Show only the answer');
    await expect(block.toggle).toHaveAttribute('title', 'Show only the answer');
    await expect(block.said).toHaveCount(0);
    await expect(block.answerField).toHaveValue('Lake Garda');
    await block.answerField.fill('Lake Como');
    await block.answerField.press('Meta+Enter');
    await expect(item.said).toHaveText('Lake Como');
    expect(await projects.block(id, question)).toMatchObject({ answer: 'Lake Como', note: null, by: { handle: me.handle } });
  });

  test('done, reads its answer boxed with no chevron, since it opens to nothing more', async ({ people, projects, timeline, overlay }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Done'), members: [me.handle!] });
    const own = await projects.place(id, { kind: 'question', title: 'Which lake?', text: QUESTION });
    const pilots = await projects.place(id, { kind: 'question', title: 'Which month?', text: PILOTS });
    await projects.answer(own, 'Q1', 'Lake Como');
    await projects.transition(id, 'finished');

    for (const [question, answer] of [
      [own, 'Lake Como'],
      [pilots, 'Lake Garda'],
    ] as const) {
      await timeline.open(id);
      await timeline.item(question).lineTitle.click();
      const block = overlay.blockAt('Q1');
      await expect(overlay.doneChip).toHaveText('Done');
      await expect(block.root).toHaveAttribute('data-closed', 'true');
      await expect(block.answered).toBeVisible();
      await expect(block.said.locator('.said')).toHaveText(answer);
      await expect(block.said.locator('.said')).toHaveClass(/\bboxed\b/);
      await expect(block.toggle).toHaveCount(0);
      await expect(block.answerField).toHaveCount(0);
    }
  });

  test('meant for the other person is answered by either', async ({ people, projects, timeline }) => {
    const ben = makeUnique('ben', 8);
    await people.other(ben, 'Ben Example');
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Hers'), members: [me.handle!, ben] });
    const question = await projects.place(id, { kind: 'question', title: 'Which bike?', text: `---\nfor: ${ben}\n---\n\n${QUESTION}` });
    await timeline.open(id);
    const item = timeline.item(question);

    await expect(item.forUser).toHaveText('for Ben Example');
    await item.block.answerField.fill('The red one');
    await item.block.answerSend.click();
    await expect(item.said).toHaveText('The red one');
    expect((await projects.block(id, question)).by).toMatchObject({ handle: me.handle });
  });
});
