/** A done work item's debrief, invented, in the overlay it opens in: off a phone the popover, on one a view. */

import type { ComponentProps, ReactNode } from 'react';
import { DebriefSheet } from '@/components/overlay/debrief-sheet';
import { PhoneViewContext } from '@/hooks/use-phone-tab';
import { surveyed } from '@/testing/item-line';
import { mount } from '@/testing/mount';
import { InProject } from '@/testing/on-timeline';

type Debrief = NonNullable<ComponentProps<typeof DebriefSheet>['debrief']>;
type Section = Debrief['sections'][number];
type Entry = Section['entries'][number];

/** An entry of its first round, by whom and in how many seconds, with neither words nor a result but what the test gives it. */
const entry = (role: string, duration: number, over: Partial<Entry> = {}): Entry => ({ role, duration, round: 1, words: null, passed: null, why: null, ...over });

/** A section name long enough to be cut short in the table. */
export const LONG = 'P1 · The schema and its migration, with a name long enough to be cut short in the table';

/** A section of its own, one of two rounds, an entry with neither words nor a result, a check's results, and a check's name again further on. */
export const SECTIONS: Section[] = [
  { name: 'The preparer', rounds: 1, duration: 1020, entries: [entry('plan-preparer', 1020, { words: 'A clear slice, which made this pleasant.' })] },
  {
    name: LONG,
    rounds: 2,
    duration: 3300,
    entries: [
      entry('code-writer', 2400, { words: 'The migration went in **cleanly**.\n\nThe review found one thing.' }),
      entry('code-reviewer', 600, { words: 'One finding: the downgrade kept the column.' }),
      entry('code-writer', 300, { round: 2, words: 'A small fix, and a fair one.', why: 'The reviewer found the downgrade kept the column' }),
    ],
  },
  { name: 'P2 · The screens', rounds: 1, duration: 6000, entries: [entry('code-writer', 6000)] },
  {
    name: 'Completion check',
    rounds: 2,
    duration: 3105,
    entries: [
      entry('sweep', 540, { passed: true }),
      entry('consult', 45, { words: 'It felt done to me.' }),
      entry('sweep', 1140, { round: 2, passed: false, why: 'The consult committed a fix, so the sweep runs again' }),
      entry('test-fixer', 1380, { round: 2, words: 'A longer wait settled it, though it felt like a patch.' }),
    ],
  },
  { name: 'P3 · An appended phase', rounds: 1, duration: 900, entries: [entry('code-writer', 900, { words: 'Quick and plain.' })] },
  { name: 'Completion check', rounds: 1, duration: 0, entries: [entry('sweep', 0, { round: 4, passed: true, why: 'Red again: the consult added P3' })] },
];

/** The work item whose debrief it is, its turn ended at 11:20 in Amsterdam. */
export const RUN = surveyed({ debriefed: true });

interface Given {
  /** The full debrief, in the debrief's place. */
  full?: boolean;
  /** What the stage session said. */
  words?: string;
  /** On a phone: a view, its arrow the test's. */
  onBack?: () => void;
}

const staged = ({ full = false, words = 'It went well, if slowly.', onBack }: Given) => {
  const sheet: ReactNode = <DebriefSheet sessionId={RUN.id} full={full} item={RUN} debrief={{ debrief: words, sections: SECTIONS }} failed={false} />;
  return (
    <InProject>
      <div className="flex h-window flex-col">
        <div className="stage">
          <PhoneViewContext value={onBack ? { back: onBack, under: null, scroll: 0, keep: () => undefined } : null}>{sheet}</PhoneViewContext>
        </div>
      </div>
    </InProject>
  );
};

/** The debrief by its parts, drawn again as another thing of it shows. */
export async function debriefOf(given: Given = {}) {
  const screen = await mount(staged(given));
  const part = (name: string) => screen.getByTestId(`debrief.${name}`);
  return {
    redraw: (next: Given) => screen.rerender(staged(next)),
    overlay: screen.getByTestId('overlay'),
    head: screen.getByTestId('overlay.head'),
    title: screen.getByTestId('overlay.title'),
    item: part('item'),
    ended: part('ended'),
    back: screen.getByTestId('overlay.back'),
    close: screen.getByTestId('overlay.close'),
    body: screen.getByTestId('overlay.body'),
    text: screen.getByTestId('debrief'),
    full: part('full'),
    index: part('index'),
    rows: part('index.row'),
    rowNames: part('index.name'),
    rowRounds: part('index.rounds'),
    rowTimes: part('index.time'),
    sections: part('section'),
  };
}
