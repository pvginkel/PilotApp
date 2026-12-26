/** Pilot's note on a block once the block is answered (F168.3): one line, in the block's panel between its head and its controls, which its chevron opens whole and folds again. */

import { expect, test } from 'vitest';
import { BlockPanel } from '@/components/timeline/block';
import type { PilotsNoteData } from '@/components/timeline/pilots-note';
import type { Block } from '@/hooks/use-timeline';
import { textsOf } from '@/testing/boxes';
import { mount } from '@/testing/mount';
import { ADA, OnTimeline } from '@/testing/on-timeline';
import { block, option } from '@/testing/timeline';
import { writes } from '@/testing/writes';

const WIND = 'The forecast for the weekend gives gusts of 60 km/h on the lake.';
const STAKES = 'Take the long stakes.';
const FUEL = 'Find the cheapest station on the way';

const noteOf = (over: Partial<PilotsNoteData>): PilotsNoteData => ({
  id: 1,
  at: '2026-10-20T09:00:00Z',
  text: null,
  suggested_answer: null,
  suggested_note: null,
  offer: null,
  offer_taken: false,
  differs: false,
  late: false,
  ...over,
});

const answered = { by: ADA, at: '2026-10-20T09:10:00Z' };

/** A block of an open document that is the person's, with Pilot's note on it. */
const noted = (asked: Block, note: PilotsNoteData) => (
  <OnTimeline>
    <article className="item open">
      <div className="item-body">
        <div className="inline-doc">
          <BlockPanel
            field={`trip/${asked.id}`}
            block={asked}
            solo={false}
            mayTake={false}
            answering={{ answer: () => undefined, done: () => undefined, saving: null }}
            choosing={false}
            starts={false}
            settled={false}
            disabled={false}
            thing={null}
            asked={null}
            flash={null}
            held={null}
            note={note}
            onOffer={(noteId) => writes().offer('trip', asked.id, noteId)}
          />
        </div>
      </div>
    </article>
  </OnTimeline>
);

async function drawn(asked: Block, note: PilotsNoteData) {
  const screen = await mount(noted(asked, note));
  const within = (part: string) => screen.getByTestId(`timeline.block.pilots-note${part}`);
  return {
    redraw: (next: Block) => screen.rerender(noted(next, note)),
    parts: () => [...screen.getByTestId('timeline.block').element().children].map((part) => part.className),
    root: within(''),
    mark: within('.mark'),
    line: within('.line'),
    text: within('.text'),
    answer: within('.answer'),
    note: within('.note'),
    offer: within('.offer'),
    start: within('.start'),
    toggle: within('.toggle'),
  };
}

test('Pilot’s note once its block is answered is one line: the triangle and what Pilot suggested, opened whole by the line itself', async () => {
  const tent = block({ section: { heading: 'Which tent?' }, options: [option('Dome', { recommended: true }), option('Tunnel')] });
  const at = await drawn(tent, noteOf({ text: WIND, suggested_answer: 'Tunnel', suggested_note: STAKES }));
  await expect.element(at.root).toHaveAttribute('data-line', 'false');

  await at.redraw({ ...tent, ...answered, answer: 'Dome' });
  await expect.element(at.root).toHaveAttribute('data-line', 'true');
  await expect.element(at.line).toHaveTextContent('Pilot would have answered Tunnel');
  await expect.element(at.mark).toHaveAttribute('title', 'Pilot’s own note on this ask, not the writer’s');
  await expect.element(at.text).not.toBeInTheDocument();

  await at.line.click();
  await expect.element(at.answer).toHaveTextContent('Tunnel');
  await expect.element(at.note).toHaveTextContent(STAKES);
});

test('Pilot’s note with no answer suggested is the start of its text once its block is answered, and a chevron that opens it whole, a long note whole, and folds it to its line again; nothing else puts it away', async () => {
  const long = `${WIND}\n\n${'The campsite closes its gate at ten and opens it at seven. '.repeat(12)}\n\n- The north field is flat.\n- The south field floods.`;
  const pitch = block({ id: 'Q1', kind: 'question', section: { heading: 'Where do we pitch?' }, ...answered, answer: 'Lake Como' });
  const at = await drawn(pitch, noteOf({ text: long }));

  expect(at.parts()).toEqual(['block-head', 'pilot-note one', 'block-controls']);
  await expect.element(at.line).toHaveTextContent(WIND);
  await expect.element(at.toggle).toHaveAttribute('aria-expanded', 'false');
  await expect.element(at.root.getByRole('button')).toHaveLength(1);
  await at.toggle.click();
  await expect.element(at.root).toHaveAttribute('data-line', 'false');
  await expect.element(at.text.css('p')).toHaveLength(2);
  expect(textsOf(at.text.css('li'))).toEqual(['The north field is flat.', 'The south field floods.']);
  await expect.element(at.text.css('li').last()).toBeVisible();
  await expect.element(at.root.getByRole('button')).toHaveLength(1);
  await expect.element(at.toggle).toHaveAttribute('aria-expanded', 'true');
  await at.toggle.click();
  await expect.element(at.line).toHaveTextContent(WIND);
});

test('Pilot’s offer on an action done before it was taken is one line naming the work, with no button that starts it', async () => {
  const van = block({ id: 'A1', kind: 'action', section: { heading: 'Book the van' }, ...answered, done: '2026-10-20T09:10:00Z' });
  const at = await drawn(van, noteOf({ offer: FUEL }));

  await expect.element(at.line).toHaveTextContent(`Work Pilot would do: ${FUEL}`);
  await at.toggle.click();
  await expect.element(at.offer).toHaveTextContent(FUEL);
  await expect.element(at.start).not.toBeInTheDocument();
});
