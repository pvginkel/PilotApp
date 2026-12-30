/**
 * Pilot's alert, where another open ask has to be answered before a Send (F168.6): opened, the last
 * line of its document's head, not scrolling with the body, and its button, which goes to the ask it
 * names; on a one-ask item at the top of its panel, over Pilot's notes. It blocks nothing. On a phone
 * it is send-alert.touch.test.tsx's; that it goes, live, is tests/timeline/send-alert.spec.ts's.
 */

import { expect, test } from 'vitest';
import { ALERT, alertIn, FIRST, GEAR, THEN } from '@/testing/alert';
import { boxOf, scrolled, textsOf } from 'pilot-ui/testing/boxes';
import { classesIn, documentIn } from '@/testing/document';
import { boxOfItem } from '@/testing/item-box';
import { AT_PROJECT } from '@/testing/on-timeline';
import { own } from '@/testing/own';
import { documentOf, sheetOf } from '@/testing/sheet';
import { block, item, option, pilotsNote } from '@/testing/timeline';

test('stands as the opened document’s head’s last line, under the segment bar, across its width, not scrolling with its body: its triangle, its text and the button that opens the ask to answer first; it blocks nothing', async () => {
  const { screen, root, title } = await sheetOf({ data: documentOf(GEAR) });
  const [head, body, discuss] = ['overlay.head', 'overlay.body', 'overlay.discuss'].map((part) => root.getByTestId(part));
  const alert = alertIn(head);
  const { segments, send } = documentIn(root);

  await expect.element(alert.root).toBeVisible();
  expect(head.element().lastElementChild).toBe(alert.root.element());
  await expect.element(alert.root).toHaveClass('gold-line');
  await expect.element(alert.root.css(':scope > svg')).toHaveLength(1);
  expect(textsOf(alert.paragraphs)).toEqual([FIRST, THEN]);
  await expect.element(alert.go).toHaveTextContent('Which field?');
  await expect.element(alert.go).toHaveAttribute('title', 'Go to D1 of “Which field?”, to answer it first');
  await expect.element(alert.toggle).not.toBeInTheDocument();
  const [shown, bar, heading, last] = [alert.root, segments.first(), title, discuss].map(boxOf);
  expect(shown.top).toBeGreaterThan(bar.bottom);
  expect(Math.abs(shown.left - heading.left)).toBeLessThanOrEqual(1);
  expect(shown.right).toBeGreaterThanOrEqual(last.right - 1);

  body.element().scrollTo(0, body.element().scrollHeight);
  await expect.poll(() => scrolled(body).top).toBeGreaterThan(0);
  expect(boxOf(alert.root).top).toBe(shown.top);

  // Nothing waits on it.
  await expect.element(send).toBeEnabled();
  await alert.go.click();
  await expect.element(screen.getByTestId('address')).toHaveTextContent(`${AT_PROJECT}/items/${ALERT.awaits.item}/blocks/D1`);
});

test('on a one-ask item stands at the top of its panel on the timeline, over Pilot’s note on its block, Pilot’s note on the item under it; it blocks nothing and goes with the read that has none', async () => {
  const [SHOP, SPIRIT] = ['The camping shop in town sells gas cartridges only.', 'Spirit burns slower in the wind.'];
  const asked = block({
    options: [option('Gas', { recommended: true }), option('Spirit')],
    pilots_note: pilotsNote({ id: 2, text: SPIRIT, suggested_answer: 'Spirit', differs: true }),
  });
  const stove = item({ id: own('stove'), title: 'Which stove?', send_alert: ALERT, pilots_note: pilotsNote({ text: SHOP }), body: [{ type: 'block', block: asked }] });
  const { root, block: panel, redraw } = await boxOfItem(stove);
  const alert = alertIn(root);

  expect(classesIn(panel.root)).toEqual(['gold-line doc-alert', 'pilot-note doc', 'pilot-note', 'block-controls']);
  await expect.element(alert.paragraphs.first()).toHaveTextContent(FIRST);
  await expect.element(alert.go).toHaveTextContent('Which field?');
  await expect.element(root.getByTestId('timeline.item.pilots-note.text')).toHaveTextContent(SHOP);
  await expect.element(root.getByTestId('timeline.item.pilots-note.mark')).toHaveAttribute('title', 'Pilot’s own note on this document, not the writer’s');
  await expect.element(panel.root.getByTestId('timeline.block.pilots-note.text')).toHaveTextContent(SPIRIT);
  // Nothing waits on it.
  await panel.option('Gas').click();
  await expect.element(panel.send).toBeEnabled();

  await redraw({ ...stove, send_alert: null });
  await expect.element(alert.root).not.toBeInTheDocument();
  expect(classesIn(panel.root)).toEqual(['pilot-note doc', 'pilot-note', 'block-controls']);
});
