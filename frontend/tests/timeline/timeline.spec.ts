/**
 * A project's timeline (F8): its items in their order under their date and step dividers (F9); an
 * item's prose as GFM, linked, whole however long, with no Show more (F29.1, F23); a concept (F78); the done line (F13.1, F13.2); a step's name in the
 * page's face, its long name cut on a phone with the line after it as long as the one before it; a short timeline at its top, no band under its last item; opened at its end, following
 * what arrives there, a new item flashing, and at its end on each project (F8.2, F1.6); the reader's
 * own open growing downward. The opening and an item's head as they are drawn are
 * opening.browser.test.tsx's and item-head.browser.test.tsx's, in src/components/timeline.
 */

import { test, expect } from '../support/fixtures';
import { makeUnique } from '../support/helpers';
import { projectAddress, type Projects } from '../support/projects';
import { PHONE_ZOOM } from '../support/screen';
import type { components } from '@/lib/api/generated/types';

type TimelineItem = components['schemas']['TimelineSchema.1fdd8ae.TimelineItemSchema'];

// The browser's time zone, which every time on the timeline is shown in.
const ZONE = 'Europe/Amsterdam';
test.use({ timezoneId: ZONE });

const format = (options: Intl.DateTimeFormatOptions) => {
  const formatter = new Intl.DateTimeFormat('en-GB', { ...options, timeZone: ZONE });
  return (at: string) => formatter.format(new Date(at));
};
const clock = format({ hour: '2-digit', minute: '2-digit' });
const day = format({ weekday: 'long', day: 'numeric', month: 'long' });
const stamp = format({ dateStyle: 'full', timeStyle: 'long' });

const DECISION = '```decision id=D1\noptions:\n  - Dome: up in five minutes\n  - Tunnel\n```\n';
const QUESTION = '```question id=Q1\n```\n';
const ACTION = 'Plug it in.\n\n```action id=A1\n```\n';

/** A day divider wherever the day changes, from what the API says the items were placed. */
function days(items: TimelineItem[]): string[] {
  return items.map((item) => day(item.created_at)).filter((label, index, labels) => label !== labels[index - 1]);
}

test.describe('The rows', () => {
  test('are the items in their order, the opening first, under a divider for the day they were placed', { tag: '@core' }, async ({
    people,
    projects,
    timeline,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Order'), members: [me.handle!] });
    await projects.place(id, { kind: 'notice', title: 'First notice', text: 'One.\n' });
    await projects.place(id, { kind: 'question', title: 'Second ask', text: QUESTION });
    await timeline.open(id);

    const { items } = await projects.timeline(id);
    const rows = await timeline.rowsRead();
    expect(rows.filter(([kind]) => kind === 'timeline.divider.day').map(([, text]) => text)).toEqual(days(items));
    expect(rows.filter(([kind]) => kind !== 'timeline.divider.day')).toEqual([
      ['timeline.opening', expect.stringContaining('You started this project')],
      ['timeline.item', expect.stringContaining('First notice')],
      ['timeline.item', expect.stringContaining('Second ask')],
    ]);
    expect(rows[0][0]).toBe('timeline.divider.day');
  });
});

test.describe('An open item', () => {
  test('draws its prose as GFM, a single `~` striking nothing, its ticket ids linked outside code, every link opening a new tab', async ({
    backendUrl,
    people,
    projects,
    timeline,
    links,
  }) => {
    await links.set({ ticket_url_template: `${backendUrl}/tickets/{id}` });
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Prose'), members: [me.handle!] });
    const text = [
      'Some **bold** words and a [page](https://example.com/page).',
      '| Card | State |\n| --- | --- |\n| RB-12 | open |',
      '- one\n- ~~two~~',
      'It takes [!-~]+ before the colon and [!-~]+ after it.',
      '`RB-13` stays code.',
    ].join('\n\n');
    const placed = await projects.place(id, { kind: 'notice', title: 'Prose', text });
    await timeline.open(id);

    const prose = timeline.item(placed).text;
    await expect(prose.locator('strong')).toHaveText('bold');
    const page = prose.getByRole('link', { name: 'page' });
    await expect(page).toHaveAttribute('href', 'https://example.com/page');
    await expect(page).toHaveAttribute('target', '_blank');
    await expect(prose.locator('table tbody tr')).toHaveCount(1);
    await expect(prose.locator('li')).toHaveCount(2);
    // Only a double `~` strikes text out; two single ones are drawn as written.
    await expect(prose.locator('del')).toHaveText(['two']);
    await expect(prose.locator('p', { hasText: 'It takes' })).toHaveText('It takes [!-~]+ before the colon and [!-~]+ after it.');
    const ticket = prose.locator('td').getByRole('link', { name: 'RB-12' });
    await expect(ticket).toHaveAttribute('href', `${backendUrl}/tickets/RB-12`);
    await expect(ticket).toHaveAttribute('target', '_blank');
    await expect(ticket).toHaveClass(/\bmention\b/);
    await expect(prose.locator('code')).toHaveText('RB-13');
    await expect(prose.locator('code a')).toHaveCount(0);
  });

  test('shows a long text whole, with no Show more, a notice’s Read alone under it', async ({ people, projects, timeline }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Whole'), members: [me.handle!] });
    const long = Array.from({ length: 30 }, (_, index) => `Paragraph ${index + 1}.`).join('\n\n');
    const whole = await projects.place(id, { kind: 'notice', title: 'Long', text: long });
    await timeline.open(id);

    const item = timeline.item(whole);
    await expect(item.text.locator('p')).toHaveCount(30);
    await expect(timeline.root.getByRole('button', { name: 'Show more' })).toHaveCount(0);
    // Nothing of it is cut: its last paragraph is there to read, and its first once scrolled to.
    expect(await item.text.evaluate((box) => box.scrollHeight - box.clientHeight)).toBe(0);
    const last = item.text.getByText('Paragraph 30.');
    await expect(last).toBeInViewport();
    const first = item.text.getByText('Paragraph 1.', { exact: true });
    await first.scrollIntoViewIfNeeded();
    await expect(first).toBeInViewport();
    // Read stands alone, right under the text, the one button of the item's body.
    await expect(item.root.locator('.item-body > .item-actions button')).toHaveText(['Read']);
    const [end, read, body] = await Promise.all([last, item.read, item.root.locator('.item-body')].map(async (each) => (await each.boundingBox())!));
    expect(Math.abs(read.y - (end.y + end.height) - 12)).toBeLessThan(1);
    expect(Math.abs(read.x - end.x)).toBeLessThan(1);
    expect(Math.abs(body.y + body.height - (read.y + read.height) - 14)).toBeLessThan(1);
  });

  test('shows its last published text with a dashed border, a concept, while its latest save is held', async ({
    people,
    projects,
    timeline,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Concept'), members: [me.handle!] });
    const placed = await projects.place(id, { kind: 'notice', title: 'Palette', text: 'Blue and green.\n' });
    expect((await projects.save(placed, 'Red.\n')).held).toBe(true);
    await timeline.open(id);

    const item = timeline.item(placed);
    await expect(item.root).toHaveAttribute('data-concept', 'true');
    expect(await item.root.evaluate((element) => getComputedStyle(element).borderTopStyle)).toBe('dashed');
    await expect(item.text).toHaveText('Blue and green.');

    expect((await projects.save(placed, '---\ntitle: Palette\n---\nRed.\n')).held).toBe(false);
    await timeline.refocus();
    await expect(item.text).toHaveText('Red.');
    await expect(item.root).toHaveAttribute('data-concept', 'false');
    expect(await item.root.evaluate((element) => getComputedStyle(element).borderTopStyle)).toBe('solid');
  });
});

test.describe('A done line', () => {
  test('is its kind’s icon, its title and when it was done, your answer and its note under the title', async ({
    people,
    projects,
    timeline,
  }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Lines'), members: [me.handle!] });
    const decision = await projects.place(id, { kind: 'decision', title: 'Which tent?', text: DECISION });
    const action = await projects.place(id, { kind: 'action', title: 'Plug it in', text: ACTION });
    await projects.answer(decision, 'D1', 'Dome', 'Lighter to carry');
    await projects.markDone(action, 'A1', 'It is plugged in.');
    await timeline.open(id);

    const items = (await projects.timeline(id)).items;
    const line = timeline.item(decision);
    await expect(line.root).toHaveAttribute('data-state', 'done');
    await expect(line.head).toHaveCount(0);
    await expect(line.line.locator('.kind-icon svg')).toHaveClass(/\blucide-message-circle-question\b/);
    await expect(line.lineTitle).toHaveText('Which tent?');
    const done = items.find((item) => item.id === decision)!.done!;
    await expect(line.lineTime).toHaveText(clock(done.at));
    await expect(line.lineTime).toHaveAttribute('title', stamp(done.at));
    await expect(line.said).toHaveText('Dome · Lighter to carry');
    await expect(line.note.locator('svg')).toHaveClass(/\blucide-sticky-note\b/);
    await expect(line.said.locator('.avatar')).toHaveCount(0);

    // An action marked Done says only what was pasted back.
    await expect(timeline.item(action).said).toHaveText('It is plugged in.');
  });

  test('retells nothing Pilot did, nor anything of an ask Finish closed unanswered', async ({ people, projects, timeline }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Settled'), members: [me.handle!] });
    const settled = await projects.place(id, {
      kind: 'decision',
      title: 'Which tent?',
      text: '```decision id=D1\noptions:\n  - Dome\n  - Tunnel\nanswer: Dome\nby: agent\nat: 2026-10-20T09:00:00Z\n```\n',
    });
    const unanswered = await projects.place(id, { kind: 'question', title: 'Which lake?', text: QUESTION });
    await projects.transition(id, 'finished');
    await timeline.open(id);

    for (const [item, title] of [
      [settled, 'Which tent?'],
      [unanswered, 'Which lake?'],
    ]) {
      await expect(timeline.item(item).lineTitle).toHaveText(title);
      await expect(timeline.item(item).said).toHaveCount(0);
    }
  });

  test('puts the other person’s avatar before her answer', async ({ people, projects, timeline }) => {
    const ben = await people.signIn({ name: 'Ben Example' });
    const id = await projects.makeWithSession({ name: makeUnique('Theirs'), members: [ben.handle!] });
    const decision = await projects.place(id, { kind: 'decision', title: 'Which tent?', text: DECISION });
    await projects.answer(decision, 'D1', 'Tunnel');
    await people.signIn();
    await timeline.open(id);

    const said = timeline.item(decision).said;
    await expect(said).toHaveText('BETunnel');
    await expect(said.locator('.avatar')).toHaveAttribute('title', 'Ben Example');
  });
});

test.describe('On a phone', () => {
  test.use({ viewport: { width: 390, height: 844 } });

  test('cuts a step’s long name short of the divider’s end, a line before it and a line after it, its face the page’s, and the timeline scrolls only down', async ({
    people,
    projects,
    timeline,
  }) => {
    const me = await people.signIn();
    const title = 'Build the card that shows every running session of the fleet, its environment and its turn';
    const id = await projects.makeWithSession({
      name: makeUnique('Long step'),
      members: [me.handle!],
      tasks: [{ id: 'build', title, status: 'in_progress' }],
    });
    await projects.place(id, { kind: 'notice', title: 'Built one', text: '---\nstep: build\n---\n\nOne.\n' });
    await timeline.open(id);

    const divider = timeline.root.getByTestId('timeline.divider.step');
    const name = divider.locator('.name');
    await expect(name).toHaveText(title);
    expect(await name.evaluate((element) => [element.scrollWidth > element.clientWidth, getComputedStyle(element).textOverflow])).toEqual([
      true,
      'ellipsis',
    ]);
    const lines = await divider.evaluate((element) => {
      const [row, cut] = [element.getBoundingClientRect(), element.querySelector('.name')!.getBoundingClientRect()];
      const line = (pseudo: string) => {
        const { width, height, backgroundColor } = getComputedStyle(element, pseudo);
        return { width: parseFloat(width), height: parseFloat(height), drawn: backgroundColor !== 'rgba(0, 0, 0, 0)' };
      };
      return { before: line('::before'), after: line('::after'), left: cut.left - row.left, right: row.right - cut.right };
    });
    // 24 by 1 px, as the page draws them at its zoom.
    expect(lines.before.width).toBeCloseTo(24, 1);
    expect(lines.before.height).toBeCloseTo(1, 1);
    expect(lines.before.drawn).toBe(true);
    expect(lines.after).toEqual(lines.before);
    // Each line and its gap beside the name.
    expect(lines.left).toBeCloseTo(36 * PHONE_ZOOM, 0);
    expect(lines.right).toBeCloseTo(36 * PHONE_ZOOM, 0);
    expect(await divider.evaluate((element) => getComputedStyle(element).fontFamily === getComputedStyle(document.body).fontFamily)).toBe(true);
    await expect(divider).not.toHaveCSS('font-family', /monospace/);
    expect(await timeline.root.evaluate((feed) => feed.scrollWidth - feed.clientWidth)).toBeLessThanOrEqual(0);
  });

  test('leaves no band under the last item at its end: 12 px of the column’s padding', async ({ people, projects, timeline }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Foot'), members: [me.handle!] });
    for (let index = 0; index < 8; index += 1) {
      await projects.place(id, { kind: 'notice', title: `Notice ${index + 1}`, text: 'A notice that takes\n\na few lines.\n' });
    }
    await timeline.open(id);
    await expect.poll(() => timeline.fromEnd()).toBeLessThan(2);

    expect(await timeline.root.locator('.feed-inner').evaluate((inner) => getComputedStyle(inner).padding)).toBe('12px');
    const feed = (await timeline.root.boundingBox())!;
    const last = (await timeline.items.last().boundingBox())!;
    // The column's padding and the item's own margin.
    expect(Math.abs(feed.y + feed.height - (last.y + last.height) - (12 + 8))).toBeLessThan(1.5);
  });
});

test.describe('Anchored to its end', () => {
  const NOTICE = 'A notice that takes\n\na few lines\n\nof the timeline.\n';
  // Taller than the page.
  const LONG = Array.from({ length: 24 }, (_, index) => `Paragraph ${index + 1} of the long notice.`).join('\n\n') + '\n';

  async function longProject(projects: Projects, member: string, name: string): Promise<string> {
    const id = await projects.makeWithSession({ name, members: [member] });
    for (let index = 0; index < 8; index += 1) {
      await projects.place(id, { kind: 'notice', title: `Notice ${index + 1}`, text: NOTICE });
    }
    return id;
  }

  test('a short timeline stands at its top', async ({ people, projects, timeline }) => {
    const me = await people.signIn();
    const id = await projects.makeWithSession({ name: makeUnique('Short'), members: [me.handle!] });
    await timeline.open(id);

    const feed = (await timeline.root.boundingBox())!;
    const [first, opening] = await Promise.all([timeline.rows.first().boundingBox(), timeline.opening.boundingBox()]);
    // The column's padding and the day divider's margin above it.
    expect(Math.abs(first!.y - feed.y - (20 + 26))).toBeLessThan(1.5);
    expect(opening!.y + opening!.height).toBeLessThan(feed.y + feed.height / 2);
  });

  test('leaves no band under the last item at its end: 20 px of the column’s padding', async ({ people, projects, timeline }) => {
    const me = await people.signIn();
    const id = await longProject(projects, me.handle!, makeUnique('Foot'));
    await timeline.open(id);
    await expect.poll(() => timeline.fromEnd()).toBeLessThan(2);

    expect(await timeline.root.locator('.feed-inner').evaluate((inner) => getComputedStyle(inner).padding)).toBe('20px 24px');
    const feed = (await timeline.root.boundingBox())!;
    const last = (await timeline.items.last().boundingBox())!;
    // The column's padding and the item's own margin.
    expect(Math.abs(feed.y + feed.height - (last.y + last.height) - (20 + 8))).toBeLessThan(1.5);
  });

  test('at its end, follows long items arriving to their end, their Read under their whole text, three in a row', async ({
    people,
    projects,
    timeline,
  }) => {
    const me = await people.signIn();
    const id = await longProject(projects, me.handle!, makeUnique('Long arrivals'));
    await timeline.open(id);
    await expect.poll(() => timeline.fromEnd()).toBeLessThan(2);

    const arrived: string[] = [];
    for (let index = 0; index < 3; index += 1) {
      arrived.push(await projects.place(id, { kind: 'notice', title: `Long ${index + 1}`, text: LONG }));
    }
    for (const each of arrived) await expect(timeline.item(each).read).toBeAttached();
    await expect(timeline.item(arrived[2]).read).toBeInViewport();
    await expect.poll(() => timeline.fromEnd()).toBeLessThan(2);
  });

  test('the reader’s own Details at its end unfolds downward, and the timeline no longer follows its end', async ({
    people,
    projects,
    timeline,
  }) => {
    const me = await people.signIn();
    const id = await longProject(projects, me.handle!, makeUnique('Own'));
    const confirmation = await projects.place(id, {
      kind: 'confirmation',
      title: 'Ship it?',
      text: `${LONG}\n\`\`\`decision id=C1\ntype: confirmation\nproposal: Push the release\nbecause: auto-pilot-off\n\`\`\`\n`,
    });
    await timeline.open(id);
    const item = timeline.item(confirmation);
    await expect(item.confirm.details).toBeInViewport();
    await expect.poll(() => timeline.fromEnd()).toBeLessThan(2);
    const top = await timeline.scrollTop();
    const head = (await item.head.boundingBox())!;

    await item.confirm.details.click();
    await expect(item.confirm.prose.locator('p')).toHaveCount(24);
    await expect.poll(() => timeline.fromEnd()).toBeGreaterThan(100);
    expect(await timeline.scrollTop()).toBe(top);
    expect(Math.abs((await item.head.boundingBox())!.y - head.y)).toBeLessThan(1);

    const later = await projects.place(id, { kind: 'notice', title: 'Later', text: NOTICE });
    await expect(timeline.item(later).root).toBeAttached();
    expect(await timeline.scrollTop()).toBe(top);
    await expect(timeline.item(later).root).not.toBeInViewport();
  });

  test('a block the reader opened at its end and closed again leaves the timeline at its end, following what arrives', async ({
    people,
    projects,
    timeline,
  }) => {
    const me = await people.signIn();
    const id = await longProject(projects, me.handle!, makeUnique('Closed again'));
    const options = ['Dome', 'Tunnel', 'Tarp', 'Bivvy', 'Hammock', 'Van'].map((option) => `  - ${option}\n`).join('');
    const decision = await projects.place(id, {
      kind: 'decision',
      title: 'Which tent?',
      text: `\`\`\`decision id=D1\noptions:\n${options}answer: Dome\nby: agent\nat: 2026-10-20T09:00:00Z\n\`\`\`\n`,
    });
    await timeline.open(id);
    const { block } = timeline.item(decision);
    await expect(block.toggle).toBeInViewport();
    await expect.poll(() => timeline.fromEnd()).toBeLessThan(2);

    await block.toggle.click();
    await expect(block.options).toHaveCount(6);
    await expect.poll(() => timeline.fromEnd()).toBeGreaterThan(100);
    await block.toggle.click();
    await expect(block.options).toHaveCount(1);
    await expect.poll(() => timeline.fromEnd()).toBeLessThan(2);

    const later = await projects.place(id, { kind: 'notice', title: 'Later', text: NOTICE });
    await expect(timeline.item(later).root).toBeAttached();
    await expect.poll(() => timeline.fromEnd()).toBeLessThan(2);
  });

  test('opens at its end, follows new items there with a flash, and stays where the reader scrolled', async ({
    people,
    projects,
    timeline,
  }) => {
    const me = await people.signIn();
    const id = await longProject(projects, me.handle!, makeUnique('Anchor'));
    await timeline.open(id);
    // The first read flashes nothing: counted at once, before a flash could have ended.
    expect(await timeline.root.locator('.fresh').count()).toBe(0);
    await expect.poll(() => timeline.fromEnd()).toBeLessThan(2);
    expect(await timeline.scrollTop()).toBeGreaterThan(0);

    const arrived = await projects.place(id, { kind: 'notice', title: 'Arrived', text: NOTICE });
    await timeline.refocus();
    const item = timeline.item(arrived);
    await expect(item.root).toHaveClass(/\bfresh\b/);
    await expect(item.root).toBeInViewport();
    await expect.poll(() => timeline.fromEnd()).toBeLessThan(2);
    await expect(timeline.items.first()).not.toHaveClass(/\bfresh\b/);
    await expect(item.root).not.toHaveClass(/\bfresh\b/);

    await timeline.scrollToTop();
    const later = await projects.place(id, { kind: 'notice', title: 'Later', text: NOTICE });
    await timeline.refocus();
    await expect(timeline.item(later).root).toHaveClass(/\bfresh\b/);
    expect(await timeline.scrollTop()).toBe(0);
    await expect(timeline.item(later).root).not.toBeInViewport();
  });

  test('stands at its end on every project it switches to', async ({ page, people, projects, projectList, timeline }) => {
    const me = await people.signIn();
    const first = makeUnique('First');
    const second = makeUnique('Second');
    const firstId = await longProject(projects, me.handle!, first);
    const secondId = await longProject(projects, me.handle!, second);
    await timeline.open(firstId);
    await expect.poll(() => timeline.fromEnd()).toBeLessThan(2);
    await timeline.scrollToTop();

    await projectList.tab(second).click();
    await expect(page).toHaveURL(projectAddress(secondId));
    await expect(timeline.items).toHaveCount(8);
    await expect.poll(() => timeline.fromEnd()).toBeLessThan(2);
    await timeline.scrollToTop();

    await projectList.tab(first).click();
    await expect(page).toHaveURL(projectAddress(firstId));
    await expect.poll(() => timeline.fromEnd()).toBeLessThan(2);
  });
});
