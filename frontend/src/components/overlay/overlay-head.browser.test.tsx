/**
 * The buttons of a head of the overlay's (F28.10, F187.2): an opened document's Pilot's job on the
 * item, its Undo, the copy of its text, the link icon and Discuss, in that order and level with its
 * title's line; the project's own documents' and an attachment's the link icon and Discuss; each
 * shown always and carrying its own thing's link. The job's button opens its session log and Undo
 * opens the document again. The session log's head is session-log-sheet.browser.test.tsx's; the job
 * live in a document's head, and a phone's head, tests/timeline/jobs.spec.ts's.
 */

import type { ReactNode } from 'react';
import { NotebookText } from 'lucide-react';
import { describe, expect, test, vi } from 'vitest';
import { AttachmentSheet } from '@/components/overlay/attachment-sheet';
import { ReadOnlyOverlay } from '@/components/overlay/read-only-overlay';
import { DocTabContext } from '@/hooks/use-doc-tabs';
import { boxOf } from '@/testing/boxes';
import { mount } from '@/testing/mount';
import { ADA, AT_PROJECT, InProject, PROJECT_ID } from '@/testing/on-timeline';
import { documentOf, sheetOf } from '@/testing/sheet';
import { attachment, done, prose, work } from '@/testing/timeline';
import { writes } from '@/testing/writes';

type Screen = Awaited<ReturnType<typeof mount>>;

const JOB = '00000000-0000-4000-8000-0000000000b1';
const NEXT = 'Deciding what is next';
const TEXT = 'We take the high road over the pass.\n';

/** A head by its parts. */
const headOf = (screen: Screen) => {
  const part = (name: string) => screen.getByTestId(`overlay.${name}`);
  return { title: part('title'), job: part('job'), pulse: part('job.pulse'), undo: part('undo'), copy: part('copy'), link: part('link'), discuss: part('discuss') };
};

const middle = ({ top, height }: DOMRect) => top + height / 2;

/** What opens in a tab of the project's screen. */
const inTab = (sheet: ReactNode) =>
  mount(
    <InProject>
      <div className="flex h-window flex-col">
        <div className="stage">
          <DocTabContext value={{ close: () => undefined, scroll: 0, keep: () => undefined }}>{sheet}</DocTabContext>
        </div>
      </div>
    </InProject>,
  );

test('Pilot’s job stands in an opened document’s head before Undo and Discuss, level with the title’s line, and opens its session log; Undo opens the document again, the job and the Undo gone', async () => {
  const onUndo = vi.fn(() => Promise.resolve());
  const open = documentOf({ title: 'The route', body: [prose(TEXT)] }, TEXT);
  const sent = {
    ...open,
    done: done({ cause: 'marked', by: ADA, undo: true }),
    job: { id: JOB, title: NEXT, work: work({ state: 'held', held_reason: 'paused', pilots_own: true, environment: null, started_at: null }) },
  };
  const { screen, redraw } = await sheetOf({ data: sent, writes: writes({ undo: onUndo }) });
  const at = headOf(screen);
  const chip = screen.getByTestId('overlay.done-chip');

  await expect.element(at.title).toHaveTextContent('The route');
  await expect.element(chip).toBeVisible();
  await expect.element(at.job).toHaveAttribute('data-form', 'running');
  await expect.element(at.job).toHaveAttribute('data-state', 'held');
  await expect.element(at.job).toHaveTextContent(NEXT);
  await expect.element(at.pulse).toBeVisible();
  await expect.element(at.undo).toHaveAccessibleName('Undo');
  const [title, button, undo, discuss] = [at.title, at.job, at.undo, at.discuss].map(boxOf) as [DOMRect, DOMRect, DOMRect, DOMRect];
  expect(button.left).toBeGreaterThan(title.right);
  expect(undo.left).toBeGreaterThanOrEqual(button.right);
  expect(discuss.left).toBeGreaterThanOrEqual(undo.right - 10);
  for (const each of [button, undo]) expect(Math.abs(middle(each) - middle(title))).toBeLessThanOrEqual(1);

  await at.job.click();
  await expect.element(screen.getByTestId('address')).toHaveTextContent(`${AT_PROJECT}/sessions/${JOB}`);

  await at.undo.click();
  expect(onUndo.mock.calls).toEqual([[sent.id]]);
  await redraw({ data: open });
  await expect.element(screen.getByTestId('timeline.item.send')).toBeVisible();
  for (const none of [chip, at.job, at.undo]) expect(none.query()).toBeNull();
});

describe('The link icon and Discuss stand always, side by side, carrying its own link,', () => {
  /** Shown with the mouse off the head, each button ending where the next starts, level with it. */
  async function expectRow(...row: ReturnType<typeof headOf>['link'][]) {
    for (const button of row) await expect.element(button).toBeVisible();
    const boxes = row.map(boxOf);
    for (const [index, box] of boxes.slice(1).entries()) {
      expect(Math.abs(boxes[index]!.right - box.left)).toBeLessThan(1);
      expect(boxes[index]!.top).toBeCloseTo(box.top, 0);
    }
  }

  test('in a document’s head after its copy', async () => {
    const packing = documentOf({ title: 'Packing', body: [prose(TEXT)] }, TEXT);
    const at = headOf((await sheetOf({ data: packing })).screen);
    await expectRow(at.copy, at.link, at.discuss);
    await expect.element(at.link).toHaveAttribute('data-link', packing.link);
  });

  test('in the project’s handbook’s head', async () => {
    const link = 'https://pilot.example.com/projects/camping/handbook';
    const read = { data: { link, title: 'Handbook', body: [prose('We camp by the lake.')], writing: false }, error: null };
    const at = headOf(
      await inTab(<ReadOnlyOverlay projectId={PROJECT_ID} read={read} showing="handbook" path="handbook.md" role="Handbook" icon={NotebookText} materialLink={() => null} />),
    );
    await expect.element(at.title).toHaveTextContent('Handbook');
    await expectRow(at.link, at.discuss);
    await expect.element(at.link).toHaveAttribute('data-link', link);
  });

  test('in an attachment’s head', async () => {
    const notes = attachment('Tent notes');
    const at = headOf(
      await inTab(
        <AttachmentSheet attachmentId={notes.id} found={{ item: documentOf({ title: 'Packing' }), attachment: notes }} failed={false}>
          The dome is lighter.
        </AttachmentSheet>,
      ),
    );
    await expect.element(at.title).toHaveTextContent('Tent notes');
    await expectRow(at.link, at.discuss);
    await expect.element(at.link).toHaveAttribute('data-link', notes.link);
  });
});
