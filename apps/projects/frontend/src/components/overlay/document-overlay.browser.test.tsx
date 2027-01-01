/**
 * An item's document as it opens in its tab, or on a phone in its view: its head, its body and its
 * foot by how the item stands (F28). A segment of its head goes to its block in its body, at once
 * under reduced motion, and an answered block fills its own, the document *Unsent*; *Send answers*
 * asks over the tab and closes it once sent (F28.4), where a review's Reviewed leaves it open; and one
 * done reads *Done* in its head and its foot, its text as Done fixed it with neither Pilot's dots nor
 * *Edited* (F13.3), its answers closed (F31.2). Opened at a block in a page that is hidden, it goes there
 * as the page is shown, and to the last of two also where that comes just then. Its head's three lines are document-head.browser.test.tsx's,
 * its tab in a project's line tests/projects/doc-tabs.spec.ts's and its view phone-views.spec.ts's there.
 */

import { describe, expect, test, vi } from 'vitest';
import { commands, page, userEvent } from 'vitest/browser';
import { formatTime, onceSized } from 'pilot-ui';
import { DEFERRED, type TimelineItem } from '@/hooks/use-timeline';
import type { TimelineWrites } from '@/hooks/use-timeline-writes';
import { putUnsentText } from '@/hooks/use-unsent-text';
import { boxOf, scrolled, textsOf } from 'pilot-ui/testing/boxes';
import { hidePage, showPage } from 'pilot-ui/testing/hiding';
import { documentIn, PITCH, TENT, trip, VAN } from '@/testing/document';
import { feedOf } from '@/testing/feed';
import { ADA } from '@/testing/on-timeline';
import { own } from '@/testing/own';
import { documentOf, sheetOf } from '@/testing/sheet';
import { block, done, item, option, PILOT, prose, timeline } from '@/testing/timeline';
import { kept, writes } from '@/testing/writes';

const AT = '2026-10-20T09:20:00Z';
/** What the foot of a document done then says. */
const DONE = `Done · ${formatTime(AT, 'stamp')}`;
const BOOKED = { ...VAN, done: AT, by: ADA, at: AT };
/** A decision of its own, which has no foot of its own while it is open. */
const oneAsk = (over: Partial<TimelineItem>) => documentOf({ kind: 'decision', title: 'Which tent?', ...over });

test('a segment goes to its block in the tab, at once under reduced motion, and flashes it there, the timeline’s under it as it was', async () => {
  await page.viewport(1280, 420);
  await commands.desktopScreen();
  const asked = item({ id: 'trip', kind: 'document', title: 'The trip', body: trip() });
  const under = documentIn((await feedOf({ data: timeline([asked]) })).item('trip'));
  const { screen, root } = await sheetOf({ data: documentOf(asked) });
  const { segment, blockAt } = documentIn(root);
  const [body, van] = [screen.getByTestId('overlay.body'), blockAt('A1').root];
  expect(boxOf(van).top).toBeGreaterThan(boxOf(body).bottom);

  // Read in the press's own task: a glide would not have moved yet.
  (segment('A1').element() as HTMLElement).click();
  expect(scrolled(body).top).toBeGreaterThan(0);
  await expect.element(van).toHaveClass('flash');
  expect(boxOf(van).top).toBeGreaterThanOrEqual(boxOf(body).top);
  expect(boxOf(van).top).toBeLessThan(boxOf(body).bottom);
  await expect.element(under.blockAt('A1').root).not.toHaveClass('flash');
});

describe('Opened at a block in a page that is hidden and shown again', () => {
  // Long enough under its last block for that to stand at the top of the view too.
  const data = documentOf({ id: 'trip', body: trip({ end: 'We pack on Thursday. '.repeat(120) }) });
  /** The document in a low window, by its body and how far it is scrolled. */
  async function opened(given: Partial<Parameters<typeof sheetOf>[0]> = {}) {
    await page.viewport(1280, 420);
    await commands.desktopScreen();
    const { screen, block: at, redraw } = await sheetOf({ data, ...given });
    const body = screen.getByTestId('overlay.body');
    return { screen, redraw, body, at: (id: string) => at(id).root, top: () => scrolled(body).top, flashing: () => screen.css('.flash').elements().map((each) => each.getAttribute('data-block-id')) };
  }

  test('it goes there as the page is shown, where a page in sight does, at the last of two blocks alone and once', async () => {
    const inSight = await opened();
    // In the draw that brings the address.
    await inSight.redraw({ block: 'A1' });
    const van = inSight.top();
    await inSight.redraw({ block: 'Q1' });
    const pitch = inSight.top();
    expect(pitch).toBeGreaterThan(0);
    expect(van).toBeGreaterThan(pitch + 100);
    await inSight.screen.unmount();

    const { redraw, body, top, flashing } = await opened();
    await hidePage();
    await redraw({ block: 'Q1' });
    await redraw({ block: 'A1' });
    await showPage();
    expect(top()).toBe(van);
    await expect.poll(flashing).toEqual(['A1']);

    // Read elsewhere, and drawn again, it goes nowhere until the next press.
    body.element().scrollTo({ top: 0 });
    await hidePage();
    await redraw({ block: 'A1' });
    await showPage();
    expect(top()).toBe(0);
    await hidePage();
    await redraw({ block: 'A1', press: 1 });
    await showPage();
    expect(top()).toBe(van);
  });

  test('the last of two stands there also where it comes in the very frame in which the page is shown', async () => {
    const inSight = await opened({ block: 'Q1' });
    const pitch = inSight.top();
    await inSight.screen.unmount();

    const { redraw, body, top, flashing } = await opened();
    await hidePage();
    await redraw({ block: 'A1' });
    const last = new Promise((done) => onceSized(body.element(), () => done(redraw({ block: 'Q1' }))));
    await showPage();
    await last;
    await new Promise((drawn) => requestAnimationFrame(() => requestAnimationFrame(drawn)));
    expect(top()).toBe(pitch);
    await expect.poll(flashing).toContain('Q1');
  });

  test('one that opens meanwhile, its read after it, stands there as on a page in sight, a text kept in a field over the block too', async () => {
    putUnsentText('trip/Q1/answer', 'By the lake,\nunder the trees,\nnot too far from the water,\nand near the shop.');
    const inSight = await opened({ block: 'A1' });
    const [van, at] = [inSight.top(), boxOf(inSight.at('A1')).top];
    await inSight.screen.unmount();

    await hidePage();
    const { redraw, top, at: blockAt, flashing } = await opened({ data: documentOf({ id: 'trip', body: null, file_name: 'trip.md', awaiting_read: true }), block: 'A1' });
    await redraw({ data, block: 'A1' });
    await showPage();
    // The field has its text's height a frame later, and moves the block.
    await expect.poll(top).toBe(van);
    expect(boxOf(blockAt('A1')).top).toBe(at);
    await expect.poll(flashing).toEqual(['A1']);
  });

  test('one left again before the page is shown is not gone to', async () => {
    const { redraw, top, flashing } = await opened();
    await hidePage();
    await redraw({ block: 'A1' });
    await redraw({ block: null });
    await showPage();
    expect(top()).toBe(0);
    expect(flashing()).toEqual([]);
  });
});

test('an answered block fills its segment in the head and has the document read Unsent', async () => {
  const answer = vi.fn<TimelineWrites['answer']>(() => Promise.resolve(kept()));
  const { screen, redraw, block: at, segment } = await sheetOf({ data: documentOf({ body: trip() }), writes: writes({ answer }) });
  const unsent = screen.getByTestId('timeline.item.unsent');
  for (const id of ['D1', 'Q1', 'A1']) await expect.element(segment(id)).not.toHaveClass('done');
  expect(unsent.query()).toBeNull();

  await at('D1').option('Tunnel').click();
  expect(answer.mock.calls).toEqual([[item().id, 'D1', { answer: 'Tunnel', note: undefined }]]);
  const [tent, pitch] = [{ ...TENT, answer: 'Tunnel', by: ADA, at: AT }, { ...PITCH, answer: 'The north shore', by: ADA, at: AT }];
  await redraw({ data: documentOf({ body: trip({ tent }) }) });
  await expect.element(segment('D1')).toHaveClass('done');
  await expect.element(segment('Q1')).not.toHaveClass('done');
  await expect.element(unsent).toHaveTextContent('Unsent');
  await expect.element(at('D1').option('Tunnel')).toHaveAttribute('data-chosen', 'true');

  await redraw({ data: documentOf({ body: trip({ tent, pitch, van: BOOKED }) }) });
  for (const id of ['Q1', 'A1']) await expect.element(segment(id)).toHaveClass('done');
});

test('Send answers asks over its tab before it sends with recommendations: Esc closes the dialog alone, Confirm sends and closes the tab', async () => {
  const [send, onClose] = [vi.fn(() => Promise.resolve()), vi.fn()];
  // An action's Done is an answer: the two blocks left each have a recommendation.
  const data = documentOf({ body: trip({ van: BOOKED }) });
  const { screen, root } = await sheetOf({ data, writes: writes({ send }), onClose });
  const press = documentIn(root).send;
  const [lines, confirm] = ['line', 'confirm'].map((part) => screen.getByTestId(`timeline.send-dialog.${part}`));

  await press.click();
  await expect.element(confirm).toBeVisible();
  expect(textsOf(lines)).toEqual(['Which tent? · Dome', 'Where do we pitch? · Lake Garda']);
  await userEvent.keyboard('{Escape}');
  await expect.element(confirm).not.toBeInTheDocument();
  await expect.element(root).toBeVisible();
  expect(onClose).not.toHaveBeenCalled();
  expect(send).not.toHaveBeenCalled();

  await press.click();
  await confirm.click();
  await expect.poll(() => onClose.mock.calls.length).toBe(1);
  expect(send.mock.calls).toEqual([[data.id]]);
});

test('a review has Reviewed in its foot, which marks it and leaves it open, Done then in its head and foot', async () => {
  const [reviewed, onClose] = [vi.fn(() => Promise.resolve()), vi.fn()];
  const plan = documentOf({ kind: 'review', title: 'The plan', body: [prose('Read the plan through.')] });
  const { screen, root, redraw } = await sheetOf({ data: plan, writes: writes({ reviewed }), onClose });
  const [button, chip, foot] = ['reviewed', 'done-chip', 'done'].map((part) => screen.getByTestId(`overlay.${part}`));

  await expect.element(button).toHaveTextContent('Reviewed');
  expect(documentIn(root).send.query()).toBeNull();
  expect(chip.query()).toBeNull();
  await button.click();
  expect(reviewed.mock.calls).toEqual([[plan.id]]);

  await redraw({ data: { ...plan, done: done({ at: AT, cause: 'marked', by: ADA }) } });
  await expect.element(chip).toHaveTextContent('Done');
  expect(button.query()).toBeNull();
  await expect.element(foot).toHaveTextContent(DONE);
  expect(onClose).not.toHaveBeenCalled();
});

describe('A done item’s document', () => {
  const notes = documentOf({
    kind: 'document',
    title: 'Packing notes',
    body: [prose('We leave on Friday.')],
    done: done({ at: AT, cause: 'marked', by: ADA }),
  });

  test('reads Done in its head and its foot, which names no one for the person’s own, and has no Send answers', async () => {
    const { screen, root, title, document } = await sheetOf({ data: notes });
    await expect.element(title).toHaveTextContent('Packing notes');
    await expect.element(document).toHaveTextContent('We leave on Friday.');
    await expect.element(screen.getByTestId('overlay.done-chip')).toHaveTextContent('Done');
    await expect.element(screen.getByTestId('overlay.done')).toHaveTextContent(DONE);
    expect(documentIn(root).send.query()).toBeNull();
  });

  test('has neither Pilot’s dots nor Edited <time> where Pilot changed it after Done, which tell of the text as it stands', async () => {
    const { screen, root, document, redraw } = await sheetOf({ data: { ...notes, writing: true } });
    const { writing, edited } = documentIn(root);
    await expect.element(document).toHaveTextContent('We leave on Friday.');
    expect(writing.query()).toBeNull();

    await redraw({ data: { ...notes, edited_at: '2026-10-20T09:40:00Z' } });
    await expect.element(document).toHaveTextContent('We leave on Friday.');
    await expect.element(screen.getByTestId('overlay.done-chip')).toHaveTextContent('Done');
    expect(edited.query()).toBeNull();
  });

  test.each([
    { what: 'a one-ask item', whose: ADA, how: done({ at: AT, by: ADA }) },
    { what: 'a finished project’s item Pilot answered', whose: PILOT, how: done({ at: AT, cause: 'finished', by: ADA }) },
  ])('of $what shows the chosen option alone, opening to every option, all disabled', async ({ whose, how }) => {
    const tent = block({ options: [option('Dome'), option('Tunnel')], answer: 'Tunnel', by: whose, at: AT });
    const { screen, document, block: at } = await sheetOf({ data: oneAsk({ body: [prose('Which tent for the trip?'), { type: 'block', block: tent }], done: how }) });
    const { root, who, toggle, options, option: row, other } = at('D1');

    await expect.element(document.css('.prose')).toHaveTextContent('Which tent for the trip?');
    await expect.element(screen.getByTestId('overlay.done-chip')).toHaveTextContent('Done');
    await expect.element(root).toHaveAttribute('data-closed', 'true');
    await expect.element(who.css('.avatar')).toHaveAttribute('title', whose.name);
    await expect.element(options).toHaveLength(1);
    await expect.element(options).toMatchTextContent('Tunnel');
    await expect.element(options).toHaveClass('chosen');
    expect(other.query()).toBeNull();

    await toggle.click();
    await expect.element(root).toHaveAttribute('data-closed', 'false');
    await expect.element(options).toHaveLength(2);
    for (const each of [row('Dome'), row('Tunnel')]) await expect.element(each).toBeDisabled();
    expect(other.query()).toBeNull();
    await expect.element(row('Tunnel')).toHaveAttribute('data-chosen', 'true');
    expect(screen.getByTestId('overlay.foot').css('button').query()).toBeNull();
  });
});

test('a document Pilot settled and marked Done names Pilot in its foot', async () => {
  const deferred = block({ answer: DEFERRED, deferral: { to: 'pitch', title: 'Pick the pitch' }, by: PILOT, at: '2026-10-20T09:00:00Z' });
  const data = documentOf({ body: [{ type: 'block', block: deferred }], done: done({ at: AT, cause: 'settled', by: PILOT }) });
  const { screen, block: at } = await sheetOf({ data });
  await expect.element(screen.getByTestId('overlay.done')).toHaveTextContent(`${DONE} · Pilot`);
  await expect.element(at('D1').deferred).toBeVisible();
});

describe('On a phone', () => {
  test('a document is a view with no maximize or cross, its title bold and Discuss level with it, its arrow back taking it off', async () => {
    await page.viewport(390, 844);
    const onClose = vi.fn();
    const { screen, root, title } = await sheetOf({ data: documentOf({ title: 'The trip', body: trip() }), view: true, onClose });
    const [head, discuss, back] = ['head', 'discuss', 'back'].map((part) => screen.getByTestId(`overlay.${part}`));

    await expect.element(root).toHaveRole('dialog');
    expect(getComputedStyle(title.element()).fontWeight).toBe('600');
    const [whole, line, button] = [head, title, discuss].map((part) => boxOf(part)).map(({ top, height }) => top + height / 2);
    expect(Math.abs(whole - line)).toBeGreaterThan(4);
    expect(Math.abs(button - line)).toBeLessThanOrEqual(1);
    for (const none of ['maximize', 'close']) expect(screen.getByTestId(`overlay.${none}`).query()).toBeNull();

    await back.click();
    expect(onClose).toHaveBeenCalledOnce();
  });

  test('a one-ask item’s view takes its choice and its block’s Send, as the timeline does, and has no foot', async () => {
    await page.viewport(390, 844);
    const answer = vi.fn<TimelineWrites['answer']>(() => Promise.resolve(kept()));
    const tent = block({ options: [option('Dome'), option('Tunnel')] });
    const asked = oneAsk({ id: own('phone ask'), body: [prose('Which tent for the trip?'), { type: 'block', block: tent }] });
    const { screen, block: at, redraw } = await sheetOf({ data: asked, view: true, writes: writes({ answer }) });
    const { option: row, send } = at('D1');

    expect(screen.getByTestId('overlay.foot').query()).toBeNull();
    await expect.element(send).toBeDisabled();
    await row('Tunnel').click();
    await expect.element(row('Tunnel')).toHaveAttribute('data-chosen', 'true');
    expect(answer).not.toHaveBeenCalled();

    await send.click();
    expect(answer.mock.calls).toEqual([[asked.id, 'D1', { answer: 'Tunnel', note: undefined }]]);
    await redraw({ data: oneAsk({ id: asked.id, body: [{ type: 'block', block: { ...tent, answer: 'Tunnel', by: ADA, at: AT } }], done: done({ at: AT, by: ADA }) }) });
    await expect.element(screen.getByTestId('overlay.done')).toHaveTextContent(DONE);
  });
});
