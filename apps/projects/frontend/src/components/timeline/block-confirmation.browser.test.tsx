/**
 * A confirmation's block in its item, Yes and No (F22.2): each only chosen, the one chosen a soft
 * button, until the block's Send (F32.3); No with a console for its reason, which may stay empty and
 * is the note (F22.3), kept in the browser until it is sent (F133), one block drawn twice, on the
 * timeline and in its tab; its done line led by a check or a cross (F22.5); an answer of Pilot's,
 * closed until it is opened to Yes and No; and, its item done, its answer alone, opening to its
 * proposal and its buttons, which take nothing (F31.2). In a document of more than one ask it is
 * confirm-answer.browser.test.tsx's.
 */

import { describe, expect, test, vi } from 'vitest';
import { userEvent } from 'vitest/browser';
import type { Block } from '@/hooks/use-timeline';
import type { TimelineWrites } from '@/hooks/use-timeline-writes';
import { cssColour } from 'pilot-ui/testing/colours';
import { held } from 'pilot-ui/testing/held';
import { blockIn, boxOfItem } from '@/testing/item-box';
import { lineOf } from '@/testing/item-line';
import { ADA } from '@/testing/on-timeline';
import { own } from '@/testing/own';
import { documentOf, sheetOf } from '@/testing/sheet';
import { confirmation, done, item, PILOT, prose } from '@/testing/timeline';
import { kept, writes } from '@/testing/writes';

const PUSH = confirmation();
/** An open confirmation of its own, whose choice and reason no other test's block shows. */
const release = (name: string, asked = PUSH) =>
  item({
    id: own(name),
    kind: 'confirmation',
    title: 'Ship 1.2?',
    body: [prose('The tag is cut and the notes are written.'), { type: 'block', block: asked }],
  });
/** The release with the person's answer, done. */
const shipped = (over: Partial<Block>, name = 'shipped') => ({
  ...release(name, { ...PUSH, by: ADA, at: '2026-10-20T09:20:00Z', ...over }),
  done: done({ by: ADA }),
});
/** An answer the record holds at once. */
const taken = () => vi.fn<TimelineWrites['answer']>(() => Promise.resolve(kept()));
/** What the browser keeps unsent, by its field. */
const unsent = () => JSON.parse(localStorage.getItem('pilot.unsent') ?? '{}') as Record<string, unknown>;

test('Yes is chosen on its button, a soft one then, and sent on Send, reading Yes in its block, not boxed, while it saves, Yes and No standing disabled', async () => {
  const write = held();
  const answer = vi.fn<TimelineWrites['answer']>(() => write.promise.then(() => kept()));
  const asked = release('yes');
  const { root, block: push } = await boxOfItem(asked, { writes: writes({ answer }) });

  await push.yes.click();
  // A press only chooses: nothing of it is sent.
  await expect.element(push.yes).toHaveClass('btn btn-soft', { exact: true });
  await expect.element(push.yes).toHaveAttribute('data-chosen', 'true');
  await expect.element(push.no).toHaveClass('btn', { exact: true });
  await expect.element(root).toHaveAttribute('data-state', 'open');
  expect(answer).not.toHaveBeenCalled();

  await push.send.click();
  await expect.element(push.said.css('.said')).toHaveTextContent('Yes');
  await expect.element(push.said.css('.said')).not.toHaveClass('boxed');
  await expect.element(push.yes).toBeDisabled();
  await expect.element(push.yes).toHaveAttribute('data-chosen', 'true');
  await expect.element(push.no).toBeDisabled();
  await expect.element(push.send).toBeDisabled();
  await expect.element(root.getByTestId('timeline.confirm.proposal')).toHaveTextContent('Push the release to production');
  expect(answer.mock.calls).toEqual([[asked.id, 'C1', { answer: 'Yes', note: undefined }]]);
});

test('No opens a reason console and is chosen while it stands open; Enter breaks the line, and Ctrl+Enter, the block’s Send, sends No with the reason', async () => {
  const answer = taken();
  const asked = release('no');
  const { root, block: push } = await boxOfItem(asked, { writes: writes({ answer }) });

  await push.no.click();
  await expect.element(push.no).toHaveAttribute('aria-expanded', 'true');
  await expect.element(root.getByTestId('timeline.confirm.console')).toBeVisible();
  await expect.element(push.reason).toHaveFocus();
  await expect.element(push.reason).toHaveAttribute('placeholder', 'No: why not? (you may leave it empty)');
  // No is chosen, a soft button; its console has no Send of its own, and the reason may stay empty.
  await expect.element(push.no).toHaveClass('btn btn-soft', { exact: true });
  await expect.element(push.yes).toHaveClass('btn', { exact: true });
  await expect.element(root.getByTestId('timeline.confirm.console.send')).not.toBeInTheDocument();
  await expect.element(push.send).toBeEnabled();

  await userEvent.keyboard('Wait for the tests,{Enter}they run tonight.');
  await expect.element(push.reason).toHaveValue('Wait for the tests,\nthey run tonight.');
  expect(answer).not.toHaveBeenCalled();
  await userEvent.keyboard('{Control>}{Enter}{/Control}');
  expect(answer.mock.calls).toEqual([[asked.id, 'C1', { answer: 'No', note: 'Wait for the tests,\nthey run tonight.' }]]);
});

describe('Its done line', () => {
  /** Leads with the answer's icon in the primary, as every other done line's kind icon: no class of its own tints it. */
  async function expectLed({ icon }: Awaited<ReturnType<typeof lineOf>>, answer: string, svg: string) {
    await expect.element(icon).toHaveAttribute('title', answer);
    await expect.element(icon.css('svg')).toHaveClass(svg);
    await expect.element(icon).toHaveClass('kind-icon', { exact: true });
    expect(getComputedStyle(icon.element()).color).toBe(cssColour('hsl(var(--primary))'));
  }

  test('leads with a check in the primary for a Yes, with nothing under its title', async () => {
    const line = await lineOf(shipped({ answer: 'Yes' }));
    await expectLed(line, 'Yes', 'lucide-check');
    await expect.element(line.said).not.toBeInTheDocument();
  });

  test('leads with a cross in the primary for a No, neither grey nor red, the reason under its title', async () => {
    const line = await lineOf(shipped({ answer: 'No', note: 'Wait for the tests,\nthey run tonight.' }));
    await expectLed(line, 'No', 'lucide-x');
    await expect.element(line.said).toHaveTextContent('Wait for the tests, they run tonight.');
    await expect.element(line.said.getByTestId('timeline.line.note').css('svg')).toHaveClass('lucide-sticky-note');
  });

  test('has nothing under its title for a No with no reason', async () => {
    const line = await lineOf(shipped({ answer: 'No' }));
    await expect.element(line.icon).toHaveAttribute('title', 'No');
    await expect.element(line.said).not.toBeInTheDocument();
  });
});

test('Esc and the cross close the reason console and give the choice back, the reason kept, drawn again too; cleared, No is sent with none', async () => {
  const answer = taken();
  const asked = release('cleared');
  const left = await boxOfItem(asked);
  const console = left.root.getByTestId('timeline.confirm.console');

  await left.block.no.click();
  await left.block.reason.fill('Not now');
  await userEvent.keyboard('{Escape}');
  await expect.element(console).not.toBeInTheDocument();
  // Nothing was chosen before the No: nothing is again, and Send waits.
  await expect.element(left.block.no).toHaveClass('btn', { exact: true });
  await expect.element(left.block.send).toBeDisabled();
  await left.block.no.click();
  await expect.element(left.block.reason).toHaveValue('Not now');
  await left.block.reasonCancel.click();
  await expect.element(console).not.toBeInTheDocument();
  expect(unsent()).toHaveProperty([`${asked.id}/C1/no`], 'Not now');

  await left.screen.unmount();
  const { block: push } = await boxOfItem(asked, { writes: writes({ answer }) });
  await push.no.click();
  await expect.element(push.reason).toHaveValue('Not now');
  await push.reason.fill('');
  await push.send.click();
  expect(answer.mock.calls).toEqual([[asked.id, 'C1', { answer: 'No', note: undefined }]]);
  await expect.poll(unsent).not.toHaveProperty([`${asked.id}/C1/choice`]);
  expect(unsent()).not.toHaveProperty([`${asked.id}/C1/no`]);
});

test('its choice stands drawn again, the No with its console open, without the focus, and its reason; the cross gives back the Yes chosen before it, which Send then sends', async () => {
  const answer = taken();
  const asked = release('again');
  const first = await boxOfItem(asked);
  await first.block.yes.click();
  await first.block.no.click();
  await expect.element(first.block.no).toHaveAttribute('data-chosen', 'true');
  await expect.element(first.block.yes).toHaveAttribute('data-chosen', 'false');
  await first.block.reason.fill('Wait for the tests.');

  await first.screen.unmount();
  const second = await boxOfItem(asked);
  await expect.element(second.block.reason).toHaveValue('Wait for the tests.');
  await expect.element(second.block.reason).not.toHaveFocus();
  await expect.element(second.block.no).toHaveClass('btn btn-soft', { exact: true });
  await second.block.reasonCancel.click();
  await expect.element(second.block.reason).not.toBeInTheDocument();
  await expect.element(second.block.yes).toHaveClass('btn btn-soft', { exact: true });
  await expect.element(second.block.no).toHaveClass('btn', { exact: true });

  await second.screen.unmount();
  const { block: push } = await boxOfItem(asked, { writes: writes({ answer }) });
  await expect.element(push.yes).toHaveAttribute('data-chosen', 'true');
  await push.send.click();
  expect(answer.mock.calls).toEqual([[asked.id, 'C1', { answer: 'Yes', note: undefined }]]);
});

test('a No’s reason typed in the item’s tab stands in its block on the timeline under it too, whose Send sends the No with it once the tab closes', async () => {
  const answer = taken();
  const asked = release('twice');
  const { block: push } = await boxOfItem(asked, { writes: writes({ answer }) });
  const { screen, root } = await sheetOf({ data: documentOf(asked) });
  const tab = blockIn(root.getByTestId('timeline.block'));
  await tab.no.click();
  await tab.reason.fill('Wait for the tests.');

  await screen.unmount();
  await expect.element(root).not.toBeInTheDocument();
  await expect.element(push.no).toHaveAttribute('data-chosen', 'true');
  await expect.element(push.reason).toHaveValue('Wait for the tests.');
  await push.send.click();
  expect(answer.mock.calls).toEqual([[asked.id, 'C1', { answer: 'No', note: 'Wait for the tests.' }]]);
});

test('answered by Pilot it reads its answer and its note in its block, closed, and opens to Yes and No for the person’s', async () => {
  const answer = taken();
  const asked = release('pilot’s', { ...PUSH, answer: 'Yes', by: PILOT, at: '2026-10-20T09:00:00Z', note: 'The checks are green.' });
  const { root, block: push } = await boxOfItem(asked, { writes: writes({ answer }) });

  await expect.element(root).toHaveAttribute('data-state', 'open');
  await expect.element(root.getByTestId('timeline.confirm.proposal')).toHaveTextContent('Push the release to production');
  await expect.element(push.who.css('.avatar')).toHaveAttribute('title', 'Pilot');
  await expect.element(push.said.css('.said')).toHaveTextContent('Yes');
  await expect.element(push.said.css('.said')).not.toHaveClass('boxed');
  await expect.element(push.note).toHaveTextContent('The checks are green.');
  await expect.element(push.yes).not.toBeInTheDocument();

  await push.toggle.click();
  await expect.element(push.yes).toBeEnabled();
  await expect.element(push.send).toBeDisabled();
  await push.no.click();
  await push.reason.fill('Hold it');
  await push.send.click();
  expect(answer.mock.calls).toEqual([[asked.id, 'C1', { answer: 'No', note: 'Hold it' }]]);
});

test.each([
  ['Yes', null],
  ['No', 'Wait for the tests.'],
])('done with a %s, it reads its answer alone, and opens on its chevron to its proposal, Yes and No standing and taking nothing, and its reason, then closes again', async (said, reason) => {
  const { screen, block } = await sheetOf({ data: documentOf(shipped({ answer: said, note: reason }, `done ${said}`)) });
  const push = block('C1');
  const proposal = push.root.getByTestId('timeline.confirm.proposal');
  const reads = async () => {
    await expect.element(push.said.css('.said')).toHaveTextContent(said);
    await expect.element(push.said.css('.said')).not.toHaveClass('boxed');
    if (reason === null) await expect.element(push.note).not.toBeInTheDocument();
    else await expect.element(push.note).toHaveTextContent(reason);
  };

  await expect.element(screen.getByTestId('overlay.done-chip')).toHaveTextContent('Done');
  await expect.element(push.kind).toHaveTextContent('Confirm');
  await expect.element(push.root).toHaveAttribute('data-closed', 'true');
  await reads();
  for (const absent of [proposal, push.yes, push.no]) await expect.element(absent).not.toBeInTheDocument();
  await expect.element(push.toggle).toHaveAttribute('aria-expanded', 'false');
  await expect.element(push.toggle).toHaveAttribute('aria-label', 'Show expansion list');

  await push.toggle.click();
  await expect.element(push.root).toHaveAttribute('data-closed', 'false');
  await expect.element(push.toggle).toHaveAttribute('aria-expanded', 'true');
  await expect.element(push.toggle).toHaveAttribute('aria-label', 'Show only the answer');
  await expect.element(proposal).toHaveTextContent('Push the release to production');
  await reads();
  await expect.element(push.yes).toBeDisabled();
  await expect.element(push.no).toBeDisabled();
  await expect.element(push.reason).not.toBeInTheDocument();

  await push.toggle.click();
  await expect.element(push.root).toHaveAttribute('data-closed', 'true');
  await reads();
  for (const absent of [proposal, push.yes]) await expect.element(absent).not.toBeInTheDocument();
});
