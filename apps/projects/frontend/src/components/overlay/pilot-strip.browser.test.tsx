/**
 * A document opened while it is Pilot's (F28.9): read only, every control drawn and taking nothing,
 * with no foot, under the gold strip that says what Pilot does on it, links the work item doing it
 * or the document that waits on the person's answer, and offers *Stop and take over* while something
 * of Pilot's on it runs, asking first in the app's one question (F67.1). Its blocks stand whole, a
 * claimed action's too, whose claim names its work item, with no note of Pilot's (F168.1) and no
 * alert (F168.6), which show once it is the person's again. Where the strip stands and its colours,
 * on a phone too. That the act stops the work and the document comes back live is
 * tests/work/claimed.spec.ts's and registered.spec.ts's there.
 */

import { describe, expect, test, vi } from 'vitest';
import { commands, page, userEvent } from 'vitest/browser';
import type { PilotsWork, TimelineItem } from '@/hooks/use-timeline';
import type { TimelineWrites } from '@/hooks/use-timeline-writes';
import { alertIn } from '@/testing/alert';
import { boxOf } from 'pilot-ui/testing/boxes';
import { coloursOf, hue } from 'pilot-ui/testing/colours';
import { trip } from '@/testing/document';
import { mount } from '@/testing/mount';
import { ADA, AT_PROJECT } from '@/testing/on-timeline';
import { CLAIM_NOTE, CUT_OVER, cutOver, DAY, DOING, HELD, ROTATING, UNDONE } from '@/testing/pilots-work';
import { documentOf, sheetOf } from '@/testing/sheet';
import { ShellKeys } from '@/testing/shell-keys';
import { pilotsNote, work } from '@/testing/timeline';
import { writes } from '@/testing/writes';

/** A phone's zoom until a size is picked (src/lib/zoom.ts): a length of the page's in the window's pixels. */
const PHONE_ZOOM = 32 / 30;

const PASS = { id: '00000000-0000-4000-8000-0000000000b5', title: 'Pre-ruling the trip' };
const PRE_RULING: PilotsWork = { doing: 'pre_ruling', work: PASS, pulse: true, asked_in: null };
const ASKING = { id: '00000000-0000-4000-8000-0000000000b6', title: 'Which token goes first?' };
/** The person's answer to the cut-over's other block. */
const FRIDAY = { ...DAY, answer: 'Friday', by: ADA, at: '2026-10-20T09:20:00Z' };

/** The cut-over once its one block left open is the claimed action, and what the work doing that does. */
const claimedOut = (over: Partial<TimelineItem> = {}) => documentOf({ ...CUT_OVER, body: cutOver({ day: FRIDAY }), pilots_work: DOING, ...over });

/** The document opened, by the parts of its strip, the question the strip asks and the sheet around it. */
async function opened(given: Parameters<typeof sheetOf>[0]) {
  const sheet = await sheetOf(given);
  const part = (name: string) => sheet.screen.getByTestId(`overlay.${name}`);
  return {
    ...sheet,
    head: part('head'),
    body: part('body'),
    foot: part('foot'),
    strip: part('pilot-strip'),
    words: part('pilot-strip.text'),
    link: part('pilot-strip.link'),
    stop: part('pilot-strip.stop'),
    ask: part('pilot-strip.stop-ask'),
    yes: part('pilot-strip.stop-ask.yes'),
    cancel: part('pilot-strip.stop-ask.cancel'),
    job: part('job'),
    address: sheet.screen.getByTestId('address'),
  };
}

test('a registered document no turn’s end has read yet has its file’s name for a title and no text, the strip saying nothing of it has been read, with no Stop and no close', async () => {
  const pilots: PilotsWork = { doing: 'awaiting_run', work: { ...PASS, title: 'Surveying the camp' }, pulse: false, asked_in: null };
  const data = documentOf({ kind: 'review', title: null, file_name: 'survey.md', body: null, awaiting_read: true, pilots_work: pilots });
  const { screen, title, strip, words, stop, foot } = await opened({ data });

  await expect.element(title).toHaveTextContent('survey.md');
  await expect.element(strip).toHaveAttribute('data-doing', 'awaiting_run');
  await expect.element(words).toHaveTextContent('Nothing of this document has been read yet.');
  await expect.element(screen.getByTestId('overlay.unread')).toHaveTextContent('Its text shows here once Pilot has read it.');
  for (const none of [stop, screen.getByTestId('overlay.failed'), foot]) expect(none.query()).toBeNull();
});

test.each<{ pilots: PilotsWork; says: string; to: string | null; stops: boolean }>([
  { pilots: PRE_RULING, says: 'Pilot is pre-ruling this document: it settles what it may, and what is left comes to you.', to: null, stops: true },
  {
    pilots: { doing: 'asking_writer', work: null, pulse: true, asked_in: null },
    says: 'Pilot asked the writer about this document and waits for the reply, then goes over it again.',
    to: null,
    stops: true,
  },
  { pilots: DOING, says: `Pilot does what is open here in ${ROTATING.title}; its Done comes with the result.`, to: `items/${ROTATING.id}`, stops: true },
  {
    pilots: { ...DOING, doing: 'waiting_on_answer', pulse: false, asked_in: ASKING },
    says: `Pilot waits on your answer to ${ASKING.title} before it goes on with what is open here.`,
    to: `documents/${ASKING.id}`,
    stops: false,
  },
])('says what Pilot does on it, over its text drawn whole, whose controls take nothing, with no foot: $pilots.doing', async ({ pilots, says, to, stops }) => {
  const { strip, words, link, stop, foot, block, document } = await opened({ data: documentOf({ body: trip(), pilots_work: pilots }) });

  await expect.element(strip).toHaveAttribute('data-doing', pilots.doing);
  await expect.element(words).toHaveTextContent(says);
  if (to === null) expect(link.query()).toBeNull();
  else await expect.element(link).toHaveAttribute('href', `${AT_PROJECT}/${to}`);
  if (stops) {
    await expect.element(stop).toHaveTextContent('Stop and take over');
    await expect.element(stop).toBeEnabled();
  } else expect(stop.query()).toBeNull();

  await expect.element(block('D1').options).toHaveLength(2);
  const [tent, pitch, van] = [block('D1'), block('Q1'), block('A1')];
  for (const control of [tent.option('Dome'), tent.option('Tunnel'), tent.other, pitch.field, pitch.send, van.paste, van.done]) await expect.element(control).toBeDisabled();
  expect(document.css('button:enabled').query()).toBeNull();
  expect(foot.query()).toBeNull();
});

test('its claimed action stands whole, no line of its section’s, its claim naming the work item that does it, whose press goes there', async () => {
  const { block, address } = await opened({ data: claimedOut() });
  const { root, note, paste, done } = block('A1');
  const claim = root.getByTestId('timeline.block.claim.work');

  expect(root.getByTestId('timeline.block.held').query()).toBeNull();
  await expect.element(claim).toHaveTextContent(ROTATING.title);
  await expect.element(note).toHaveTextContent(CLAIM_NOTE);
  await expect.element(paste).toBeDisabled();
  await expect.element(done).toBeDisabled();
  await claim.click();
  await expect.element(address).toHaveTextContent(`${AT_PROJECT}/items/${ROTATING.id}`);
});

test('the strip stands under the head, over the body, the pass’s job in the head, gold, its words at 4.5:1 or better in either theme', async () => {
  const job: TimelineItem['job'] = { ...PASS, work: work({ pilots_own: true, environment: null }) };
  const { head, strip, body, job: running } = await opened({ data: documentOf({ body: trip(), pilots_work: PRE_RULING, job }) });
  await expect.element(running).toHaveAttribute('data-form', 'running');
  await expect.element(running).toHaveAttribute('href', `${AT_PROJECT}/sessions/${PASS.id}`);

  const [over, gold, under] = [head, strip, body].map(boxOf);
  expect(gold!.top).toBeCloseTo(over!.bottom, 0);
  expect(under!.top).toBeCloseTo(gold!.bottom, 0);
  for (const colorScheme of ['light', 'dark'] as const) {
    await commands.emulateMedia({ colorScheme });
    expect(document.documentElement.dataset.theme).toBe(colorScheme);
    const { ratio, background } = coloursOf(strip.element());
    expect(ratio, `the strip’s contrast in ${colorScheme}`).toBeGreaterThanOrEqual(4.5);
    expect(Math.abs(hue(background) - 44), `the strip’s hue in ${colorScheme}`).toBeLessThan(5);
  }
});

test('shows neither Pilot’s notes nor Pilot’s alert, which stand once the document is the person’s again, a note written since saying so in its triangle', async () => {
  const NIGHTLY = 'The token is also in the nightly job.';
  const RUNNER = { item: 'runner', block: 'Q1', title: 'Which runner?' };
  const day = { ...FRIDAY, pilots_note: pilotsNote({ suggested_answer: 'Monday', differs: true }) };
  const read = (token: typeof HELD, note: Parameters<typeof pilotsNote>[0], pilots: PilotsWork | null) =>
    claimedOut({
      body: cutOver({ token: { ...token, pilots_note: pilotsNote(note) }, day }),
      pilots_work: pilots,
      send_alert: { text: 'Answer which runner first: the cut-over moves the jobs to it.', awaits: RUNNER },
    });
  const { screen, body, strip, block, redraw } = await opened({ data: read(HELD, { text: NIGHTLY }, DOING) });
  const noteOf = (id: string, name = '') => block(id).root.getByTestId(`timeline.block.pilots-note${name}`);
  const alert = alertIn(screen.getByTestId('overlay.head'));

  await expect.element(strip).toBeVisible();
  await expect.element(block('D1').answered).toBeVisible();
  expect(body.getByTestId('timeline.block.pilots-note').query()).toBeNull();
  expect(alert.root.query()).toBeNull();

  await redraw({ data: read(UNDONE, { text: NIGHTLY }, null) });
  expect(strip.query()).toBeNull();
  await expect.element(alert.go).toHaveTextContent('Which runner?');
  await expect.element(block('A1').root.getByTestId('timeline.block.undone')).toBeVisible();
  await expect.element(noteOf('A1', '.text')).toHaveTextContent(NIGHTLY);
  await expect.element(noteOf('A1', '.mark')).toHaveAttribute('data-late', 'false');
  await expect.element(noteOf('D1', '.line')).toHaveTextContent('Pilot would have answered Monday');

  await redraw({ data: read(UNDONE, { text: 'The nightly job runs at two.', late: true }, null) });
  await expect.element(noteOf('A1', '.text')).toHaveTextContent('The nightly job runs at two.');
  await expect.element(noteOf('A1', '.mark')).toHaveAttribute('data-late', 'true');
  await expect.element(noteOf('A1', '.mark')).toHaveAttribute('title', 'Pilot’s own note on this ask, not the writer’s, written since it came to you');
});

describe('Stop and take over', () => {
  test('asks first, its act in the danger’s colour under a square, the focus on Cancel; Cancel, Esc and a press outside, on the strip’s link too, leave the work running and the focus back on it', async () => {
    await mount(<ShellKeys />);
    const onClose = vi.fn();
    const { root, link, stop, ask, yes, cancel, address } = await opened({ data: claimedOut(), onClose });

    await stop.click();
    await expect.element(ask).toHaveTextContent('Stop and take overCancel');
    await expect.element(yes).toHaveClass('btn-danger');
    await expect.element(yes).toHaveAttribute('title', 'Stop Pilot’s work on it: the document is yours then');
    await expect.element(yes.css('svg')).toHaveClass('lucide-square');
    await expect.element(cancel).toHaveFocus();
    await expect.element(stop).toHaveAttribute('aria-expanded', 'true');
    await cancel.click();
    await expect.element(ask).not.toBeInTheDocument();

    // A write of any kind fails the test.
    for (const dismiss of [() => cancel.click(), () => userEvent.keyboard('{Escape}'), () => link.click({ force: true })]) {
      await stop.click();
      await expect.element(cancel).toHaveFocus();
      await dismiss();
      await expect.element(ask).not.toBeInTheDocument();
      await expect.element(stop).toHaveFocus();
      await expect.element(address).toHaveTextContent('/');
    }
    await expect.element(root).toBeVisible();
    expect(onClose).not.toHaveBeenCalled();
  });

  test('its act takes the document over, and the read that has it the person’s takes the strip and the question away, the action’s controls live under its head', async () => {
    const takeOver = vi.fn<TimelineWrites['takeOver']>(() => Promise.resolve());
    const { strip, stop, ask, yes, block, screen, redraw } = await opened({ data: claimedOut(), writes: writes({ takeOver }) });

    await stop.click();
    await yes.click();
    expect(takeOver.mock.calls).toEqual([[CUT_OVER.id]]);
    await redraw({ data: claimedOut({ body: cutOver({ token: UNDONE, day: FRIDAY }), pilots_work: null }) });
    for (const gone of [strip, ask]) expect(gone.query()).toBeNull();
    await expect.element(block('A1').done).toBeEnabled();
    await expect.element(block('A1').root.getByTestId('timeline.block.undone')).toBeVisible();
    await expect.element(screen.getByTestId('timeline.item.send')).toBeVisible();
  });
});

test('on a phone the strip stands under the head across the screen, Stop and take over under its words at the right', async () => {
  await page.viewport(390, 844);
  const { head, strip, words, stop } = await opened({ data: documentOf({ body: trip(), pilots_work: PRE_RULING }), view: true });

  await expect.element(stop).toBeVisible();
  const [over, gold, says, button] = [head, strip, words, stop].map(boxOf);
  expect(gold!.top).toBeCloseTo(over!.bottom, 0);
  expect(gold!.left).toBe(over!.left);
  expect(gold!.width).toBe(over!.width);
  expect(button!.top).toBeGreaterThanOrEqual(says!.bottom - 1);
  expect(button!.right).toBeCloseTo(gold!.right - 14 * PHONE_ZOOM, 0);
});
