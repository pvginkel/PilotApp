/** A draft's `project.md` as the API gives it, invented, each test's own fields over it; and the answers of its asks as the test's own calls, every other one refused with a `console.error`, which fails the test. */

import type { ProjectDocument } from '@/hooks/use-document';
import type { AnswerWrites } from '@/hooks/use-item-writes';
import { section } from '@/testing/document';
import { block, option, prose } from '@/testing/timeline';

const LINK = 'https://pilot.example.com/projects/camping/project';

/** The link of the draft's decision, "Where do we sleep?". */
export const SLEEP_LINK = `${LINK}/blocks/D1-where-do-we-sleep`;

/** A summer trip with a decision and a question open, which nobody is writing. */
export const draftOf = (over: Partial<ProjectDocument> = {}): ProjectDocument => ({
  title: 'Summer trip',
  body: [
    prose('A week by the lake.'),
    ...section('Where do we sleep?', block({ options: [option('Tent'), option('Cabin')], link: SLEEP_LINK })),
    ...section('How many go?', block({ id: 'Q1', kind: 'question' })),
  ],
  link: LINK,
  writing: false,
  ...over,
});

const unexpected = (name: keyof AnswerWrites) => (): Promise<never> => {
  console.error(`The test gave no write \`${name}\``);
  return Promise.reject(new Error(name));
};

export const draftWrites = (): AnswerWrites => ({ answer: unexpected('answer'), done: unexpected('done') });
