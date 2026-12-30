/**
 * A decision's block in its item, from its choice to the answer its Send gives (F19, F32.3): the
 * choice, moved by a press and kept in the browser until it is sent; Other's console, whose words
 * are the choice while it stands open; one block drawn twice, on the timeline and in its tab; and
 * an answer of Pilot's or a deferral, closed until it is opened to every option (F31).
 */

import { expect, test, vi } from 'vitest';
import { userEvent } from 'vitest/browser';
import { Popover } from '@/components/shared/popover';
import type { TimelineWrites } from '@/hooks/use-timeline-writes';
import { DEFERRED } from '@/hooks/use-timeline';
import { boxOf } from 'pilot-ui/testing/boxes';
import { held } from 'pilot-ui/testing/held';
import { blockIn, boxOfItem } from '@/testing/item-box';
import { mount } from '@/testing/mount';
import { own } from '@/testing/own';
import { documentOf, sheetOf } from '@/testing/sheet';
import { ShellKeys } from '@/testing/shell-keys';
import { block, item, option, PILOT } from '@/testing/timeline';
import { kept, writes } from '@/testing/writes';

const TENT = block({ options: [option('Dome', { text: 'up in five minutes', recommended: true }), option('Tunnel')] });
/** The tent as Pilot answered it. */
const PILOTS = (answer: string) => ({ ...TENT, answer, by: PILOT, at: '2026-10-20T09:00:00Z', note: 'The forecast is dry.' });
/** An open decision item of its own, whose choice no other test's block shows. */
const decision = (name: string, asked = TENT) => item({ id: own(name), body: [{ type: 'block', block: asked }] });
/** An answer the record holds at once. */
const taken = () => vi.fn<TimelineWrites['answer']>(() => Promise.resolve(kept()));
/** What the browser keeps unsent, by its field. */
const unsent = () => JSON.parse(localStorage.getItem('pilot.unsent') ?? '{}') as Record<string, unknown>;

test('agrees to a proposal through its one row and Send, the row tinted as the recommendation, Other under it', async () => {
  const answer = taken();
  const asked = decision('proposal', block({ proposal: 'Take the dome' }));
  const { block: dome } = await boxOfItem(asked, { writes: writes({ answer }) });

  await expect.element(dome.options).toHaveLength(1);
  await expect.element(dome.options).toHaveTextContent('Take the dome');
  await expect.element(dome.options).toHaveClass('single');
  await expect.element(dome.options).toHaveClass('recommended');
  await expect.element(dome.other).toBeVisible();

  await dome.options.click();
  await expect.element(dome.options).toHaveClass('chosen');
  expect(answer).not.toHaveBeenCalled();
  await dome.send.click();
  expect(answer.mock.calls).toEqual([[asked.id, 'D1', { answer: 'Agree', note: undefined }]]);
});

test('a one-ask item’s Send waits for a choice at the right end of the block’s last row, a press only choosing and another moving the choice, which the browser keeps until it is sent', async () => {
  const answer = taken();
  const asked = decision('chosen');
  const { block: tent } = await boxOfItem(asked, { writes: writes({ answer }) });

  await expect.element(tent.send).toHaveTextContent('Send');
  await expect.element(tent.send.css('svg')).toHaveClass('lucide-send');
  await expect.element(tent.send).toHaveClass('btn-primary');
  await expect.element(tent.send).toBeDisabled();
  const [rows, send] = [boxOf(tent.root.css('.options')), boxOf(tent.send)];
  expect(send.top).toBeGreaterThanOrEqual(rows.bottom);
  expect(send.right).toBeCloseTo(rows.right, 0);
  // The last of the block's controls.
  expect(tent.root.css('button').last().element()).toBe(tent.send.element());

  await tent.option('Tunnel').click();
  await expect.element(tent.option('Tunnel')).toHaveClass('chosen');
  for (const row of [tent.option('Tunnel'), tent.option('Dome'), tent.other]) {
    await expect.element(row).toBeEnabled();
    await expect.element(row).not.toHaveClass('faded');
  }
  await expect.element(tent.send).toBeEnabled();
  await tent.option('Dome').click();
  await expect.element(tent.option('Dome')).toHaveAttribute('data-chosen', 'true');
  await expect.element(tent.option('Tunnel')).toHaveAttribute('data-chosen', 'false');
  expect(answer).not.toHaveBeenCalled();
  expect(unsent()).toHaveProperty([`${asked.id}/D1/choice`], { answer: 'Dome', typing: false });

  await tent.send.click();
  expect(answer.mock.calls).toEqual([[asked.id, 'D1', { answer: 'Dome', note: undefined }]]);
  await expect.poll(unsent).not.toHaveProperty([`${asked.id}/D1/choice`]);
});

test('the option sent is filled while it saves, the others faded, Other among them, and nothing takes a press', async () => {
  const write = held();
  const answer = vi.fn<TimelineWrites['answer']>(() => write.promise.then(() => kept()));
  const asked = decision('saving');
  const { block: tent } = await boxOfItem(asked, { writes: writes({ answer }) });

  await tent.option('Tunnel').click();
  await tent.send.click();
  await expect.element(tent.option('Tunnel')).toHaveClass('chosen');
  await expect.element(tent.option('Tunnel')).toBeDisabled();
  await expect.element(tent.option('Dome')).toHaveClass('faded');
  await expect.element(tent.option('Dome')).toBeDisabled();
  await expect.element(tent.send).toBeDisabled();
  await expect.element(tent.other).toHaveClass('faded');
  await expect.element(tent.other).toBeDisabled();
  await expect.element(tent.other).toHaveTextContent('OtherSomething else');
  expect(answer.mock.calls).toEqual([[asked.id, 'D1', { answer: 'Tunnel', note: undefined }]]);
});

test('Other’s words typed in the item’s tab stand in its block on the timeline under it too, whose Send sends them once the tab closes', async () => {
  const answer = taken();
  const asked = decision('twice');
  const { block: tent } = await boxOfItem(asked, { writes: writes({ answer }) });
  const { screen, root } = await sheetOf({ data: documentOf(asked) });
  const tab = blockIn(root.getByTestId('timeline.block'));

  await tab.other.click();
  await tab.consoleField.fill('The van');
  await expect.element(tab.send).toBeEnabled();

  await screen.unmount();
  await expect.element(root).not.toBeInTheDocument();
  await expect.element(tent.consoleField).toHaveValue('The van');
  await expect.element(tent.send).toBeEnabled();
  await tent.send.click();
  expect(answer.mock.calls).toEqual([[asked.id, 'D1', { answer: 'The van', note: undefined }]]);
});

test('Other’s console takes its place with its field and a cross, with no Send of its own in an item of its own; Enter breaks the line and Ctrl+Enter, the block’s Send, sends the words as typed', async () => {
  const answer = taken();
  const asked = decision('words');
  const { block: tent } = await boxOfItem(asked, { writes: writes({ answer }) });

  await tent.other.click();
  await expect.element(tent.other).not.toBeInTheDocument();
  await expect.element(tent.console).toBeVisible();
  await expect.element(tent.consoleField).toHaveFocus();
  await expect.element(tent.consoleField).toHaveAttribute('placeholder', 'Other: in your own words');
  // The block's Send sends its words, and waits for them.
  await expect.element(tent.consoleSend).not.toBeInTheDocument();
  await expect.element(tent.send).toBeDisabled();
  await expect.element(tent.consoleCancel).toHaveAttribute('title', 'Cancel (Esc)');
  // Ctrl+Enter sends nothing while it holds no words.
  await userEvent.keyboard('{Control>}{Enter}{/Control}');
  expect(answer).not.toHaveBeenCalled();

  await userEvent.keyboard('Neither:{Enter}the van.');
  await expect.element(tent.consoleField).toHaveValue('Neither:\nthe van.');
  expect(answer).not.toHaveBeenCalled();

  await userEvent.keyboard('{Control>}{Enter}{/Control}');
  expect(answer.mock.calls).toEqual([[asked.id, 'D1', { answer: 'Neither:\nthe van.', note: undefined }]]);
});

test('Other’s console closes on its cross and on Esc in its field, keeping what was typed in its row, unchosen, drawn again too, until Send sends it', async () => {
  const answer = taken();
  const asked = decision('kept');
  const left = await boxOfItem(asked);
  const { block: tent } = left;

  await tent.other.click();
  await tent.consoleField.fill('Not yet');
  await tent.consoleCancel.click();
  await expect.element(tent.console).not.toBeInTheDocument();
  await expect.element(tent.other.css('.desc')).toHaveTextContent('Not yet');
  await expect.element(tent.other).toHaveAttribute('data-chosen', 'false');
  await expect.element(tent.send).toBeDisabled();

  await tent.other.click();
  await expect.element(tent.consoleField).toHaveValue('Not yet');
  await expect.element(tent.consoleField).toHaveFocus();
  await userEvent.keyboard('{Escape}');
  await expect.element(tent.console).not.toBeInTheDocument();
  expect(unsent()).toHaveProperty([`${asked.id}/D1/other`], 'Not yet');

  await left.screen.unmount();
  const { block: again } = await boxOfItem(asked, { writes: writes({ answer }) });
  await again.other.click();
  await expect.element(again.consoleField).toHaveValue('Not yet');
  await again.send.click();
  expect(answer.mock.calls).toEqual([[asked.id, 'D1', { answer: 'Not yet', note: undefined }]]);
  await expect.poll(unsent).not.toHaveProperty([`${asked.id}/D1/other`]);
  expect(unsent()).not.toHaveProperty([`${asked.id}/D1/choice`]);
});

test('Esc outside its field closes Other’s console after everything else, the usage ring’s popover too, though that opened first', async () => {
  const beside = await mount(
    <>
      <ShellKeys />
      <Popover
        label="The week’s usage"
        className="usage-pop"
        testId="usage"
        layer="usage"
        trigger={({ toggle }) => (
          <button type="button" className="btn" onClick={toggle}>
            Usage
          </button>
        )}
      >
        <p>38 % of the week</p>
      </Popover>
    </>,
  );
  const popover = beside.getByTestId('usage');
  const { block: tent } = await boxOfItem(decision('esc'));

  await beside.getByRole('button', { name: 'Usage' }).click();
  await expect.element(popover).toBeVisible();
  // By the keyboard, since a press on Other would close the popover, being outside it.
  (tent.other.element() as HTMLElement).focus();
  await userEvent.keyboard('{Enter}');
  await expect.element(tent.console).toBeVisible();
  (tent.consoleField.element() as HTMLElement).blur();
  await userEvent.keyboard('{Escape}');
  await expect.element(popover).not.toBeInTheDocument();
  await expect.element(tent.console).toBeVisible();
  await userEvent.keyboard('{Escape}');
  await expect.element(tent.console).not.toBeInTheDocument();
});

test('an answer of Pilot’s reads closed under a head with Pilot’s avatar, opens to every option on its chevron or its answer, and gives way to the person’s', async () => {
  const answer = taken();
  const asked = decision('settled', PILOTS('Dome'));
  const { root, block: tent } = await boxOfItem(asked, { writes: writes({ answer }) });

  await expect.element(root).toHaveAttribute('data-state', 'open');
  await expect.element(tent.kind).toHaveTextContent('Decision');
  await expect.element(tent.answered).toHaveTextContent('Answered');
  await expect.element(tent.time).toHaveTextContent('11:00');
  await expect.element(tent.who.css('.avatar')).toHaveAttribute('title', 'Pilot');
  await expect.element(tent.toggle).toHaveAttribute('aria-expanded', 'false');
  await expect.element(tent.toggle).toHaveAttribute('aria-label', 'Show expansion list');
  await expect.element(tent.toggle).toHaveAttribute('title', 'Show expansion list');

  // Closed: the chosen option alone, its note under it, which opens the block as the chevron does.
  await expect.element(tent.options).toHaveLength(1);
  await expect.element(tent.options).toHaveAttribute('title', 'Show expansion list');
  await expect.element(tent.options.css('.label')).toHaveTextContent('Dome');
  await expect.element(tent.options.css('.desc')).toHaveTextContent('up in five minutes');
  await expect.element(tent.note).toHaveTextContent('The forecast is dry.');
  await expect.element(tent.note.css('svg')).toHaveClass('lucide-sticky-note');
  await expect.element(tent.other).not.toBeInTheDocument();

  await tent.toggle.click();
  await expect.element(tent.toggle).toHaveAttribute('aria-expanded', 'true');
  await expect.element(tent.toggle).toHaveAttribute('aria-label', 'Show only the answer');
  await expect.element(tent.options).toHaveLength(2);
  await expect.element(tent.option('Dome')).toHaveAttribute('data-chosen', 'true');
  await expect.element(tent.option('Dome').getByTestId('timeline.block.note')).toHaveTextContent('The forecast is dry.');
  for (const row of [tent.option('Tunnel'), tent.other]) {
    await expect.element(row).toBeEnabled();
    await expect.element(row).not.toHaveClass('faded');
  }
  // Pilot's answer is no choice of the person's: Send waits for one.
  await expect.element(tent.send).toBeDisabled();

  await tent.toggle.click();
  await expect.element(tent.options).toHaveLength(1);
  await tent.options.click();
  await expect.element(tent.options).toHaveLength(2);

  // The person's choice shows in the place of Pilot's answer, whose note stays with Pilot's.
  await tent.option('Tunnel').click();
  await expect.element(tent.option('Tunnel')).toHaveAttribute('data-chosen', 'true');
  await expect.element(tent.option('Dome')).toHaveAttribute('data-chosen', 'false');
  await expect.element(tent.note).not.toBeInTheDocument();
  expect(answer).not.toHaveBeenCalled();
  await tent.send.click();
  expect(answer.mock.calls).toEqual([[asked.id, 'D1', { answer: 'Tunnel', note: undefined }]]);
});

/** The block reads Pilot's answer and its note, closed, and nothing of a choice. */
async function expectPilots(tent: ReturnType<typeof blockIn>) {
  await expect.element(tent.root).toHaveAttribute('data-closed', 'true');
  await expect.element(tent.options).toHaveLength(1);
  await expect.element(tent.options.css('.label')).toHaveTextContent('Dome');
  await expect.element(tent.note).toHaveTextContent('The forecast is dry.');
  await expect.element(tent.send).not.toBeInTheDocument();
}

test('Pilot’s answer and its note read closed, whatever the person chose and has not sent, drawn again; opened, the choice and its Send', async () => {
  const asked = decision('chosen over', PILOTS('Dome'));
  const left = await boxOfItem(asked);
  await left.block.toggle.click();
  await left.block.option('Tunnel').click();
  await expect.element(left.block.option('Tunnel')).toHaveAttribute('data-chosen', 'true');

  await left.screen.unmount();
  const { block: tent } = await boxOfItem(asked);
  await expectPilots(tent);
  await tent.toggle.click();
  await expect.element(tent.option('Tunnel')).toHaveAttribute('data-chosen', 'true');
  await expect.element(tent.option('Dome')).toHaveAttribute('data-chosen', 'false');
  await expect.element(tent.send).toBeEnabled();
});

test('a block the person holds a choice on closes onto Pilot’s answer as Pilot gives one', async () => {
  const asked = decision('answered under');
  const { redraw, block: tent } = await boxOfItem(asked);
  await tent.option('Tunnel').click();
  await expect.element(tent.send).toBeEnabled();

  await redraw({ ...asked, body: [{ type: 'block', block: PILOTS('Dome') }] });
  await expectPilots(tent);
});

test('Pilot’s answer in free words is Other’s row, which reopens the console with them for Cmd+Enter to send', async () => {
  const answer = taken();
  const asked = decision('pilot’s words', PILOTS('The van, not a tent'));
  const { block: tent } = await boxOfItem(asked, { writes: writes({ answer }) });

  await expect.element(tent.options).toHaveLength(1);
  await expect.element(tent.options.css('.label')).toHaveTextContent('Other');
  await expect.element(tent.options.css('.desc')).toHaveTextContent('The van, not a tent');

  await tent.options.click();
  await expect.element(tent.other).toHaveAttribute('data-chosen', 'true');
  await expect.element(tent.other.css('.desc')).toHaveTextContent('The van, not a tent');
  await tent.other.click();
  await expect.element(tent.consoleField).toHaveValue('The van, not a tent');
  await expect.element(tent.consoleField).toHaveFocus();
  await userEvent.keyboard('{Meta>}{Enter}{/Meta}');
  expect(answer.mock.calls).toEqual([[asked.id, 'D1', { answer: 'The van, not a tent', note: undefined }]]);
});

test('a deferred block reads “Deferred to <task>” under who deferred, its note under it; opened, every option, none chosen', async () => {
  const deferred = { ...PILOTS(DEFERRED), deferral: { to: 'ship', title: 'Ship it' }, note: 'Decide once the van is booked.' };
  const { block: tent } = await boxOfItem(decision('deferred', deferred));

  await expect.element(tent.deferred.css('.said')).toHaveTextContent('Deferred to Ship it');
  await expect.element(tent.deferred.css('em')).toHaveTextContent('Ship it');
  await expect.element(tent.deferred.getByTestId('timeline.block.note')).toHaveTextContent('Decide once the van is booked.');
  await expect.element(tent.who.css('.avatar')).toHaveAttribute('title', 'Pilot');
  await expect.element(tent.options).not.toBeInTheDocument();
  await expect.element(tent.other).not.toBeInTheDocument();

  await tent.toggle.click();
  await expect.element(tent.deferred).toBeVisible();
  await expect.element(tent.options).toHaveLength(2);
  expect(tent.root.css('[data-chosen="true"]').query()).toBeNull();
  await expect.element(tent.other.css('.desc')).toHaveTextContent('Something else');
});
