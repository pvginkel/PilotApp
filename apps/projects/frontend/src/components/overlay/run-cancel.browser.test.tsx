/**
 * The Cancel in the foot of a document a run of Pilot's put to the person while it holds a block of
 * another document (F28.9): the line that says what it is part of, linking each document it takes a
 * block back of, and the button that names each block by its own section's heading, else by its
 * document's title. It asks first in the app's one question (F67.1, D211), its act's words naming
 * what it closes and what it gives back. On a phone a long name wraps inside the foot. When a run
 * offers it, and that it closes every document of the run at once, is the backend's
 * (tests/services/timeline/test_timeline_reads.py, item_service/test_item_service_take_over.py
 * there), and the act on a real run tests/work/claimed.spec.ts's.
 */

import { expect, test, vi } from 'vitest';
import { page, userEvent } from 'vitest/browser';
import type { ItemDocument } from '@/hooks/use-document';
import type { TimelineWrites } from '@/hooks/use-timeline-writes';
import { boxOf } from 'pilot-ui/testing/boxes';
import { mount } from '@/testing/mount';
import { ADA, AT_PROJECT } from '@/testing/on-timeline';
import { CUT_OVER, TOKEN } from '@/testing/pilots-work';
import { documentOf, sheetOf } from '@/testing/sheet';
import { ShellKeys } from '@/testing/shell-keys';
import { block, done } from '@/testing/timeline';
import { writes } from '@/testing/writes';

type Cancel = NonNullable<ItemDocument['cancel']>;

const ROLL_OUT = { id: '00000000-0000-4000-8000-0000000000b7', title: 'The roll-out' };
const [ASKING, NOTING] = [
  { id: '00000000-0000-4000-8000-0000000000b6', title: 'Which token goes first?' },
  { id: '00000000-0000-4000-8000-0000000000b8', title: 'Where the token is used' },
];
/** An action the Cancel takes back, under its section's heading or under its document's title alone. */
const action = (document: Cancel['takes_back'][number]['document'], heading: string | null): Cancel['takes_back'][number] => ({
  document,
  block: 'A1',
  heading,
  kind: 'action',
  research: false,
});
const CLAIMED = action(CUT_OVER, TOKEN);

/** What the run asks the person, whose Cancel is `cancel`. */
const asking = (cancel: Partial<Cancel> = {}) =>
  documentOf({
    ...ASKING,
    kind: 'question',
    body: [{ type: 'block', block: block({ id: 'Q1', kind: 'question' }) }],
    cancel: { takes_back: [CLAIMED], also_closes: [], ...cancel },
  });

/** The document opened, by the parts of its foot's Cancel. */
async function opened(given: Parameters<typeof sheetOf>[0]) {
  const { screen, redraw } = await sheetOf(given);
  const part = (name: string) => screen.getByTestId(`overlay.${name}`);
  return {
    redraw,
    foot: part('foot'),
    done: part('done'),
    back: part('back'),
    line: part('cancel.line'),
    links: part('cancel.link'),
    button: part('cancel'),
    ask: part('cancel-ask'),
    yes: part('cancel-ask.yes'),
    cancel: part('cancel-ask.cancel'),
    address: screen.getByTestId('address'),
  };
}

test('says it is part of the work on the first document and names the action it takes back; asks first, its act End that work in the danger’s colour, the focus on Cancel; Cancel, Esc and a press outside, on the line’s link too, leave the run as it was', async () => {
  await mount(<ShellKeys />);
  const onClose = vi.fn();
  const { line, links, button, ask, yes, cancel, address } = await opened({ data: asking(), onClose });

  await expect.element(line).toHaveTextContent(`Pilot asks this as part of its work on ${CUT_OVER.title}.`);
  await expect.element(links).toHaveAttribute('href', `${AT_PROJECT}/documents/${CUT_OVER.id}`);
  await expect.element(button).toHaveTextContent(`Cancel and take back “${TOKEN}”`);
  await button.click();
  await expect.element(ask).toHaveTextContent('End that workCancel');
  await expect.element(yes).toHaveClass('btn-danger');
  await expect.element(yes).toHaveAttribute('title', `End that work: this document closes for good, with no Undo, and “${TOKEN}” is yours again`);
  await expect.element(yes.css('svg')).toHaveClass('lucide-x');
  await expect.element(button).toBeVisible();
  await expect.element(line).toBeVisible();
  await cancel.click();
  await expect.element(ask).not.toBeInTheDocument();

  // A write of any kind fails the test.
  for (const dismiss of [() => cancel.click(), () => userEvent.keyboard('{Escape}'), () => links.click({ force: true })]) {
    await expect.element(button).toHaveFocus();
    await userEvent.keyboard('{Enter}');
    await expect.element(cancel).toHaveFocus();
    await dismiss();
    await expect.element(ask).not.toBeInTheDocument();
    await expect.element(button).toHaveFocus();
    await expect.element(address).toHaveTextContent('/');
  }
  expect(onClose).not.toHaveBeenCalled();
});

test('its act cancels the document, and the read that has it done takes the Cancel and its question away', async () => {
  const cancel = vi.fn<TimelineWrites['cancel']>(() => Promise.resolve());
  const { button, ask, yes, done: foot, redraw } = await opened({ data: asking(), writes: writes({ cancel }) });

  await button.click();
  await yes.click();
  expect(cancel.mock.calls).toEqual([[ASKING.id]]);
  await redraw({ data: { ...asking(), cancel: null, done: done({ cause: 'cancelled', by: ADA }) } });
  await expect.element(foot).toBeVisible();
  for (const gone of [button, ask]) expect(gone.query()).toBeNull();
});

test('links both documents a run holds an action of and names each action, one with no section of its own by its document’s title', async () => {
  const { line, links, button, yes } = await opened({ data: asking({ takes_back: [CLAIMED, action(ROLL_OUT, null)] }) });

  await expect.element(line).toHaveTextContent(`Pilot asks this as part of its work on ${CUT_OVER.title} and ${ROLL_OUT.title}.`);
  await expect.element(links).toHaveLength(2);
  expect(links.elements().map((link) => link.getAttribute('href'))).toEqual([CUT_OVER, ROLL_OUT].map(({ id }) => `${AT_PROJECT}/documents/${id}`));
  await expect.element(button).toHaveTextContent(`Cancel and take back “${TOKEN}” and “${ROLL_OUT.title}”`);
  await button.click();
  await expect
    .element(yes)
    .toHaveAttribute('title', `End that work: this document closes for good, with no Undo, and “${TOKEN}” and “${ROLL_OUT.title}” are yours again`);
});

test('its act’s words name the other document the run put to the person, which it closes too', async () => {
  const { button, yes } = await opened({ data: asking({ also_closes: [NOTING] }) });

  await button.click();
  await expect
    .element(yes)
    .toHaveAttribute('title', `End that work: this document and “${NOTING.title}” close for good, with no Undo, and “${TOKEN}” is yours again`);
});

test('on a phone names the action whole, its words wrapping inside the foot, a long name inside itself; its question stands inside the window, and a press outside, on the view’s arrow back too, only dismisses it', async () => {
  await page.viewport(390, 844);
  const heading = 'Rotate the CI token on Jenkins and in GitHub Actions, then set PILOT_NOTIFICATION_BRIDGE_TOKEN_REFERENCE_NAME';
  const onClose = vi.fn();
  const { foot, button, ask, yes, cancel, back } = await opened({ data: asking({ takes_back: [action(CUT_OVER, heading)] }), view: true, onClose });

  await expect.element(button).toHaveTextContent(`Cancel and take back “${heading}”`);
  expect(boxOf(button).right).toBeLessThanOrEqual(boxOf(foot).right);
  const { scrollWidth, clientWidth } = button.element();
  expect(scrollWidth).toBeLessThanOrEqual(clientWidth);

  await button.click();
  await expect.element(cancel).toHaveFocus();
  for (const each of [ask, yes, cancel]) await expect.element(each).toBeInViewport({ ratio: 1 });
  await back.click({ force: true });
  await expect.element(ask).not.toBeInTheDocument();
  await expect.element(button).toHaveFocus();
  expect(onClose).not.toHaveBeenCalled();
});
