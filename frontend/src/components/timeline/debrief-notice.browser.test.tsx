/**
 * The debrief's notice open (F26.12, F26.13): its head and its title, then each work item it
 * carries with the time its stage took (F26.17), Pilot's lines where the pass wrote any (F52.4),
 * and Details, closed whenever the box is first drawn, holding each work item's debrief; its Read,
 * which writes for itself, is the test's own button in its place.
 */

import { afterEach, beforeEach, describe, expect, test, vi } from 'vitest';
import type { Locator } from 'vitest/browser';
import { DebriefNotice } from '@/components/timeline/debrief-notice';
import type { TimelineItem } from '@/hooks/use-timeline';
import { boxOf, textsOf } from '@/testing/boxes';
import { mount } from '@/testing/mount';
import { AT_PROJECT, OnTimeline } from '@/testing/on-timeline';
import { item } from '@/testing/timeline';

type Carried = NonNullable<TimelineItem['debriefs']>[number];

const SUBJECT = 'Slice 058 · The search page';
const PLANNING: Carried = {
  id: '00000000-0000-4000-8000-0000000000d1',
  title: 'Planning slice 058 · The search page',
  debrief: 'A clear slice to plan.\n\nThe **review** asked one question.',
  ended_at: '2026-10-20T08:10:00Z',
  stage_time: 31,
  notable: null,
};
const RUN: Carried = {
  id: '00000000-0000-4000-8000-0000000000d2',
  title: 'Running slice 058 · The search page',
  debrief: 'It went well, if slowly.',
  ended_at: '2026-10-20T08:55:00Z',
  stage_time: 1380,
  notable: null,
};
const NOTABLE = 'The phone’s layout cost a round **again**, as it did in slice 057.\n\n- The review sent the page back once.\n- The plan left the layout open.';

const noticeOf = (...debriefs: Carried[]) => item({ kind: 'debrief_notice', form: 'debrief_notice', title: `Debrief · ${SUBJECT}`, debriefs });

/** The notice in its item's box, `drawn` telling one drawing of it from the next. */
const boxed = (notice: TimelineItem, drawn = 1) => (
  <OnTimeline>
    <article key={drawn} className="item open">
      <DebriefNotice item={notice}>
        <div className="item-actions">
          <button type="button" className="btn btn-primary">
            Read
          </button>
        </div>
      </DebriefNotice>
    </article>
  </OnTimeline>
);

async function opened(...debriefs: Carried[]) {
  const screen = await mount(boxed(noticeOf(...debriefs)));
  const partOf = (testId: string, id: string) => screen.css(`[data-testid="${testId}"][data-item-id="${id}"]`);
  return {
    screen,
    kind: screen.getByTestId('timeline.item.kind'),
    title: screen.getByTestId('timeline.item.title'),
    stages: screen.getByTestId('timeline.debrief.stage'),
    stage: ({ id }: Carried) => ({
      title: partOf('timeline.debrief.stage', id).getByTestId('timeline.debrief.stage.title'),
      time: partOf('timeline.debrief.stage', id).getByTestId('timeline.debrief.stage.time'),
    }),
    notable: screen.getByTestId('timeline.debrief.notable'),
    details: screen.getByTestId('timeline.debrief.details'),
    debriefs: screen.getByTestId('timeline.debrief'),
    carried: ({ id }: Carried) => {
      const root = partOf('timeline.debrief', id);
      return {
        root,
        title: root.getByTestId('timeline.debrief.title'),
        ended: root.getByTestId('timeline.debrief.ended'),
        text: root.getByTestId('timeline.debrief.text'),
        full: root.getByTestId('timeline.debrief.full'),
        sessionLog: root.getByTestId('timeline.debrief.session-log'),
      };
    },
    read: screen.getByRole('button', { name: 'Read' }),
  };
}

const idsOf = (locator: Locator) => locator.elements().map((element) => element.getAttribute('data-item-id'));

beforeEach(() => {
  // The day the work ended, whose times stand as the clock alone.
  vi.useFakeTimers({ toFake: ['Date'], now: new Date('2026-10-20T12:00:00Z') });
});

afterEach(() => {
  vi.useRealTimers();
});

describe('The debrief’s notice', () => {
  test('has the Debrief’s notebook and “Notice” in its head, “Debrief · <subject>” its title, then each work item it carries, in timeline order, with the time its stage took, and Details, closed, right under them where Pilot wrote no lines; Details opens, per work item, its title, the time its turn ended, its debrief whole as prose, Full debrief and Session log, and Less closes them; Read under the whole', async () => {
    const box = await opened(PLANNING, RUN);

    await expect.element(box.kind).toHaveTextContent('Notice');
    await expect.element(box.kind.css('svg.lucide-notebook-pen')).toBeVisible();
    await expect.element(box.screen.getByTestId('timeline.item.urgent')).not.toBeInTheDocument();
    await expect.element(box.title).toHaveTextContent(`Debrief · ${SUBJECT}`);

    // The box opens with the work items it carries, each with its stage's time.
    expect(idsOf(box.stages)).toEqual([PLANNING.id, RUN.id]);
    await expect.element(box.stage(PLANNING).title).toHaveTextContent(PLANNING.title);
    await expect.element(box.stage(PLANNING).time).toHaveTextContent('<1m');
    await expect.element(box.stage(RUN).title).toHaveTextContent(RUN.title);
    await expect.element(box.stage(RUN).time).toHaveTextContent('23m');
    expect(boxOf(box.stage(PLANNING).title).top).toBeGreaterThanOrEqual(boxOf(box.title).bottom);

    // Pilot wrote no lines: Details stands right under the times, closed.
    await expect.element(box.notable).not.toBeInTheDocument();
    await expect.element(box.details).toHaveTextContent('Details');
    await expect.element(box.details).toHaveAttribute('aria-expanded', 'false');
    await expect.element(box.details.css('svg.lucide-chevron-down')).toBeVisible();
    await expect.element(box.debriefs).not.toBeInTheDocument();
    const under = boxOf(box.details).top - boxOf(box.stage(RUN).time).bottom;
    expect(under).toBeGreaterThanOrEqual(0);
    expect(under).toBeLessThan(12);

    await box.details.click();
    await expect.element(box.details).toHaveTextContent('Less');
    await expect.element(box.details).toHaveAttribute('aria-expanded', 'true');
    await expect.element(box.details.css('svg.lucide-chevron-up')).toBeVisible();
    expect(idsOf(box.debriefs)).toEqual([PLANNING.id, RUN.id]);
    // The times stay above what Details holds.
    await expect.element(box.stages).toHaveLength(2);
    expect(boxOf(box.carried(PLANNING).root).top).toBeGreaterThan(boxOf(box.details).top);
    for (const { work, ended, paragraphs } of [
      { work: PLANNING, ended: '10:10', paragraphs: ['A clear slice to plan.', 'The review asked one question.'] },
      { work: RUN, ended: '10:55', paragraphs: [RUN.debrief] },
    ]) {
      const carried = box.carried(work);
      await expect.element(carried.title).toHaveTextContent(work.title);
      await expect.element(carried.ended).toHaveAttribute('datetime', work.ended_at);
      await expect.element(carried.ended).toHaveTextContent(ended);
      expect(textsOf(carried.text.css('p'))).toEqual(paragraphs);
      await expect.element(carried.full).toHaveTextContent('Full debrief');
      await expect.element(carried.full).toHaveAttribute('href', `${AT_PROJECT}/sessions/${work.id}/debrief/full`);
      await expect.element(carried.sessionLog).toHaveTextContent('Session log');
      await expect.element(carried.sessionLog).toHaveAttribute('href', `${AT_PROJECT}/sessions/${work.id}`);
    }
    await expect.element(box.carried(PLANNING).text.css('strong')).toHaveTextContent('review');

    // Read under the whole, after the last work item it carries.
    expect(boxOf(box.read).top).toBeGreaterThan(boxOf(box.carried(RUN).root).bottom);

    await box.details.click();
    await expect.element(box.details).toHaveTextContent('Details');
    await expect.element(box.debriefs).not.toBeInTheDocument();
    await expect.element(box.stages).toHaveLength(2);
    await expect.element(box.read).toBeVisible();
  });

  test('shows Pilot’s notable events as Markdown between the times and Details, each carried work item’s in timeline order, and lines the pass writes later in it', async () => {
    const box = await opened(PLANNING, RUN);
    await expect.element(box.stages).toHaveLength(2);
    await expect.element(box.notable).not.toBeInTheDocument();

    await box.screen.rerender(boxed(noticeOf(PLANNING, { ...RUN, notable: NOTABLE })));
    await expect.element(box.notable.css('p')).toHaveTextContent('The phone’s layout cost a round again, as it did in slice 057.');
    await expect.element(box.notable.css('strong')).toHaveTextContent('again');
    expect(textsOf(box.notable.css('li'))).toEqual(['The review sent the page back once.', 'The plan left the layout open.']);
    // Between the times and Details, which stays closed and holds none of them.
    expect(boxOf(box.notable).top).toBeGreaterThanOrEqual(boxOf(box.stage(RUN).time).bottom);
    expect(boxOf(box.details).top).toBeGreaterThanOrEqual(boxOf(box.notable).bottom);
    await expect.element(box.details).toHaveAttribute('aria-expanded', 'false');
    await expect.element(box.debriefs).not.toBeInTheDocument();
    await box.details.click();
    await expect.element(box.debriefs).toHaveLength(2);
    await expect.element(box.debriefs.getByText('The review sent the page back once.')).not.toBeInTheDocument();
    await expect.element(box.notable.css('li')).toHaveLength(2);

    // Lines written again replace the ones that stood there; the planning's come first.
    const stopped = { ...RUN, notable: 'The run stopped for the first time.' };
    await box.screen.rerender(boxed(noticeOf(PLANNING, stopped)));
    await expect.element(box.notable.css('p')).toHaveTextContent('The run stopped for the first time.');
    await box.screen.rerender(boxed(noticeOf({ ...PLANNING, notable: 'The planning took three rounds.' }, stopped)));
    await expect.poll(() => textsOf(box.notable.css('p'))).toEqual(['The planning took three rounds.', 'The run stopped for the first time.']);
  });

  test('closes Details whenever the box is drawn anew, whether it is open the page’s own', async () => {
    const box = await opened(PLANNING, { ...RUN, notable: NOTABLE });
    await expect.element(box.details).toHaveAttribute('aria-expanded', 'false');
    await box.details.click();
    await expect.element(box.debriefs).toHaveLength(2);

    // A read of the timeline leaves it as the person set it.
    const read = noticeOf(PLANNING, { ...RUN, notable: 'The run stopped for the first time.' });
    await box.screen.rerender(boxed(read));
    await expect.element(box.notable.css('p')).toHaveTextContent('The run stopped for the first time.');
    await expect.element(box.debriefs).toHaveLength(2);

    await box.screen.rerender(boxed(read, 2));
    await expect.element(box.stages).toHaveLength(2);
    await expect.element(box.details).toHaveTextContent('Details');
    await expect.element(box.details).toHaveAttribute('aria-expanded', 'false');
    await expect.element(box.debriefs).not.toBeInTheDocument();
  });

  test('has no line left of a work item’s part under Details, and sizes its title line between the body’s text and the box’s title', async () => {
    const box = await opened(PLANNING, RUN);
    await box.details.click();
    await expect.element(box.debriefs).toHaveLength(2);
    const sizeOf = (locator: Locator) => parseFloat(getComputedStyle(locator.element()).fontSize);

    for (const work of [PLANNING, RUN]) {
      const carried = box.carried(work);
      const { borderLeftWidth, paddingLeft } = getComputedStyle(carried.root.element());
      expect({ borderLeftWidth, paddingLeft }).toEqual({ borderLeftWidth: '0px', paddingLeft: '0px' });
      // Its text starts where the box's title does.
      expect(boxOf(carried.title).left).toBe(boxOf(box.title).left);
      expect(boxOf(carried.text).left).toBe(boxOf(box.title).left);
      expect(sizeOf(carried.title)).toBeGreaterThan(sizeOf(carried.text.css('p').first()));
      expect(sizeOf(carried.title)).toBeLessThan(sizeOf(box.title));
      expect(sizeOf(carried.ended)).toBe(sizeOf(carried.title));
    }
  });
});
