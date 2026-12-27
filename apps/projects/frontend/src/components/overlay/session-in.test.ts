import { describe, expect, test } from 'vitest';
import { sessionIn } from '@/components/overlay/session-in';
import { item, work } from '@/testing/timeline';

const RUN = item({ id: 'run', kind: 'work', form: 'work', work: work() });
const ASK = item({ id: 'ask' });
const read = { data: { items: [ASK, RUN] }, error: null };

describe('The session a log’s address names', () => {
  test('is the work item of that id, with its work', () => {
    expect(sessionIn(read, 'run')).toEqual({ item: RUN, work: RUN.work, failed: false });
  });

  test('is none, and the log did not load, where the timeline holds no such item, or one that is no work item', () => {
    expect(sessionIn(read, 'another')).toEqual({ item: undefined, work: undefined, failed: true });
    expect(sessionIn(read, 'ask')).toMatchObject({ work: undefined, failed: true });
  });

  test('is none yet until the timeline is read, and did not load where that read failed', () => {
    expect(sessionIn({ data: undefined, error: null }, 'run')).toEqual({ item: undefined, work: undefined, failed: false });
    expect(sessionIn({ data: undefined, error: new Error('refused') }, 'run')).toMatchObject({ failed: true });
  });
});
