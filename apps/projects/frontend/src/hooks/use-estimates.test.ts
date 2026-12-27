/** What of the work items' badges is compared as a move comes in (F156.8): a change of it reads the estimates at once, so that the head's badge follows. */

import { expect, test } from 'vitest';
import { badgesOf } from '@/hooks/use-estimates';
import { estimate, item, work } from '@/testing/timeline';

type Estimate = Parameters<typeof estimate>[0];

/** What is compared of a timeline whose one work item has the estimate, none for null. */
const badges = (of: Estimate | null) =>
  badgesOf({
    archive_question: null,
    conversations: [],
    finished_at: null,
    items: [item({ kind: 'work', form: 'work', work: work({ estimate: of === null ? null : estimate(of) }) })],
    ready_after: null,
    unhung_attachments: [],
  });

test('A mark set or taken back is a change, the badge the em dash throughout, since its sentence turns on it; the time a run has taken is none', () => {
  const outrun = badges({ longer_than_usual: 'outrun', marked: false });
  expect(badges({ longer_than_usual: 'outrun', marked: true })).not.toBe(outrun);
  expect(badges({ longer_than_usual: null })).not.toBe(outrun);
  expect(badges({ longer_than_usual: 'outrun', marked: false, ran_seconds: 9_000 })).toBe(outrun);
  expect(badges(null)).toBe('');
});
