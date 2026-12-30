/**
 * A confirmation's card (F22): compact and yellow, drawn as an action is, its reason line with the
 * ground as tooltip (F22.1), its title, the proposal as its text, full width, and Yes and No in its
 * block under it (F22.2); and its prose folded under Details, which Less folds again (F22.4). What
 * its block takes is block-confirmation.browser.test.tsx's, the words of every ground why.test.ts's.
 */

import { expect, test } from 'vitest';
import type { BodyPart } from '@/hooks/use-timeline';
import { boxOf, textsOf } from 'pilot-ui/testing/boxes';
import { boxOfItem } from '@/testing/item-box';
import { own } from '@/testing/own';
import { confirmation, item, prose } from '@/testing/timeline';

const BEFORE = 'The tag is cut and the notes are written.';
const AFTER = 'The push carries two commits.';
const PUSH: BodyPart = { type: 'block', block: confirmation() };

/** The card of an open confirmation, `body` its text and its block, by its parts. */
async function cardOf(name: string, body: BodyPart[]) {
  const { root, ...card } = await boxOfItem(item({ id: own(name), kind: 'confirmation', title: 'Ship 1.2?', body }));
  return {
    ...card,
    root,
    why: root.getByTestId('timeline.item.why'),
    proposal: root.getByTestId('timeline.confirm.proposal'),
    details: root.getByTestId('timeline.confirm.details'),
    prose: root.getByTestId('timeline.confirm.prose'),
  };
}

test('is a compact yellow card drawn as an action: its reason line, the title, the proposal its text, full width, Yes and No plain buttons in its block under it, Send at their row’s end, no paste-back, no Other, the prose folded', async () => {
  const card = await cardOf('card', [prose(BEFORE), PUSH, prose(AFTER)]);
  const { root, block, proposal } = card;

  await expect.element(root).toHaveClass('confirm');
  expect(getComputedStyle(root.element()).backgroundImage).toContain('linear-gradient');
  await expect.element(card.kind).toHaveTextContent('Confirm');
  await expect.element(card.kind.css('svg')).toHaveClass('lucide-shield');
  await expect.element(card.why).toHaveTextContent('Auto pilot off');
  await expect.element(card.why).toHaveAttribute('title', 'Pilot asks because auto pilot is off; under auto pilot it would go ahead');
  await expect.element(card.title).toHaveTextContent('Ship 1.2?');
  await expect.element(proposal).toHaveTextContent('Push the release to production');
  await expect.element(block.root).toHaveAttribute('data-block-id', 'C1');
  await expect.element(block.head).not.toBeInTheDocument();
  await expect.element(block.yes).toHaveTextContent('Yes');
  await expect.element(block.yes).toHaveAttribute('title', 'Yes: Push the release to production');
  await expect.element(block.no).toHaveTextContent('No');
  await expect.element(block.no).toHaveAttribute('title', 'No, and say why');
  // An action's options in an item of its own: plain buttons, neither the primary, green nor red.
  await expect.element(block.yes).toHaveClass('btn', { exact: true });
  await expect.element(block.no).toHaveClass('btn', { exact: true });
  // The block's Send, the primary, waits for the choice.
  await expect.element(block.send).toHaveTextContent('Send');
  await expect.element(block.send).toHaveClass('btn-primary');
  await expect.element(block.send.css('svg')).toHaveClass('lucide-send');
  await expect.element(block.send).toBeDisabled();
  await expect.element(block.root.css('button')).toHaveLength(3);
  await expect.element(block.paste).not.toBeInTheDocument();
  await expect.element(block.other).not.toBeInTheDocument();

  // The proposal is the card's text: the title's colour, the card's whole width, over its block.
  expect(getComputedStyle(proposal.element()).color).toBe(getComputedStyle(card.title.element()).color);
  const [title, text, panel] = [card.title, proposal, block.root].map(boxOf);
  expect(text.left).toBeCloseTo(title.left, 0);
  expect(text.width).toBeCloseTo(title.width, 0);
  expect(panel.top).toBeGreaterThanOrEqual(text.bottom);
  // Yes and No stand in one row inside it, Yes first.
  const [yes, no, send, row] = [block.yes, block.no, block.send, block.root.css('.item-actions')].map(boxOf);
  expect(yes.top).toBeGreaterThan(panel.top);
  expect(no.top).toBeCloseTo(yes.top, 0);
  expect(no.left).toBeGreaterThan(yes.right);
  // Send ends their row, at its right.
  expect(send.top).toBeCloseTo(yes.top, 0);
  expect(send.right).toBeCloseTo(row.right, 0);
  expect(send.left).toBeGreaterThan(no.right + 40);

  await expect.element(card.prose).not.toBeInTheDocument();
  await expect.element(root).not.toMatchTextContent(BEFORE);
});

test('unfolds its prose under Details, on the left and never underlined, which Less folds again; with no prose it has no Details', async () => {
  const card = await cardOf('details', [prose(BEFORE), PUSH, prose(AFTER)]);
  const { details, proposal } = card;
  const underline = () => getComputedStyle(details.element()).textDecorationLine;
  const left = () => Math.abs(boxOf(details).left - boxOf(proposal).left);

  await expect.element(details).toHaveTextContent('Details');
  await expect.element(details).toHaveAttribute('aria-expanded', 'false');
  expect(left()).toBeLessThan(1);
  await details.hover();
  expect(underline()).toBe('none');
  await details.click();
  await expect.element(details).toHaveTextContent('Less');
  expect(left()).toBeLessThan(1);
  expect(underline()).toBe('none');
  // The words before the block and after it stand a paragraph apart, as a document's parts do.
  const parts = card.prose.css(':scope > .prose');
  expect(textsOf(parts)).toEqual([BEFORE, AFTER]);
  const { fontSize, marginTop } = getComputedStyle(parts.nth(1).element());
  expect(parseFloat(marginTop)).toBeCloseTo(0.7 * parseFloat(fontSize), 1);
  await details.click();
  await expect.element(card.prose).not.toBeInTheDocument();

  await card.screen.unmount();
  const bare = await cardOf('bare', [PUSH]);
  await expect.element(bare.block.yes).toBeVisible();
  await expect.element(bare.details).not.toBeInTheDocument();
});
