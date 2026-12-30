/**
 * A done line's actions under the mouse (F13.8): what the line says shows always, its actions — Open,
 * Undo, the link icon and Discuss, side by side with no gap (F187.2) — only while the mouse is on the
 * line or the focus in it, taking no room until then and adding no height; its Undo only while the
 * record offers it (F14.1). On a work item's quiet line they are item.browser.test.tsx's, on a screen
 * with no hover item.touch.test.tsx's, on a phone item-line-phone.touch.test.tsx's.
 */

import { expect, test } from 'vitest';
import { userEvent, type Locator } from 'vitest/browser';
import { boxOf } from 'pilot-ui/testing/boxes';
import { lineOf } from '@/testing/item-line';
import { ADA } from '@/testing/on-timeline';
import { attachment, block, done, item } from '@/testing/timeline';

/** A decision answered with a note, an attachment on it, its Undo offered. */
const TENT = item({
  body: [{ type: 'block', block: block({ answer: 'Tunnel', note: 'Lighter to carry', by: ADA, at: '2026-10-20T09:20:00Z' }) }],
  attachments: [attachment('Tent notes')],
  done: done({ by: ADA, undo: true }),
});

const heightOf = (locator: Locator) => boxOf(locator).height;

test('show only under the mouse or with the focus in the line, taking no room and adding no height; what it says shows always', async () => {
  const at = await lineOf(TENT);
  const actions = [at.open, at.undo, at.link, at.discuss];

  await expect.element(at.root).toHaveAttribute('data-state', 'done');
  expect(at.line.element().matches(':hover')).toBe(false);
  for (const action of actions) {
    await expect.element(action).toBeInTheDocument();
    await expect.element(action).not.toBeVisible();
  }
  for (const said of [at.icon, at.title, at.said, at.attachment, at.time]) await expect.element(said).toBeVisible();
  const [line, title, clip] = [at.line, at.title, at.attachment].map(boxOf);

  await at.line.hover();
  for (const action of actions) await expect.element(action).toBeVisible();
  expect(heightOf(at.line)).toBe(line!.height);
  // The actions take the title's room, before the indicator, which stays and touches them.
  expect(boxOf(at.title).width).toBeLessThan(title!.width - 3 * 20);
  expect(boxOf(at.attachment).left).toBe(clip!.left);
  // The link icon immediately left of Discuss, the icons side by side with no gap (F187.2).
  expect(boxOf(at.link).right).toBeCloseTo(boxOf(at.discuss).left, 0);
  expect(boxOf(at.discuss).right).toBeCloseTo(clip!.left, 0);
  for (const action of actions) {
    expect(boxOf(action).top).toBeGreaterThanOrEqual(line!.top);
    expect(boxOf(action).bottom).toBeLessThanOrEqual(line!.bottom);
  }

  await userEvent.unhover(at.line);
  for (const action of actions) await expect.element(action).not.toBeVisible();
  expect(boxOf(at.title).width).toBe(title!.width);
  expect(boxOf(at.attachment).left).toBe(clip!.left);

  // From the keyboard: the focus on the title shows them, and Tab goes on through them.
  (at.title.element() as HTMLElement).focus();
  await expect.element(at.open).toBeVisible();
  for (const next of [...actions, at.attachment]) {
    await userEvent.tab();
    await expect.element(next).toHaveFocus();
  }
  await expect.element(at.discuss).toBeVisible();
  expect(heightOf(at.line)).toBe(line!.height);
});

test.each([
  { what: 'an ask Finish closed unanswered', which: item({ ...TENT, body: [{ type: 'block', block: block() }], done: done({ cause: 'finished', by: ADA }) }) },
  { what: 'one answered before the project finished', which: { ...TENT, done: done({ by: ADA }) } },
])('have no Undo where the record offers none: $what', async ({ which }) => {
  const at = await lineOf(which);
  await at.line.hover();
  await expect.element(at.discuss).toBeVisible();
  expect(at.undo.query()).toBeNull();
});
