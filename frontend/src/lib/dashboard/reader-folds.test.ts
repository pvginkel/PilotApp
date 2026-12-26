/** Where a long text folds in the reader (F165.5): the first lines each kind shows and what is past them. */

import { expect, test } from 'vitest';
import { foldHeight, parted } from '@/lib/dashboard/reader-folds';
import { lines } from '@/testing/reader';

test('A text shows the first lines of its kind, six of a result, three of thinking and of an entry, and the rest is past its fold; one of no more is all in them', () => {
  expect(parted(lines(7), 'result')).toEqual([lines(6), 'line 7']);
  expect(parted(lines(6), 'result')).toEqual([lines(6), null]);
  expect(parted(lines(5), 'thinking')).toEqual([lines(3), 'line 4\nline 5']);
  expect(parted(`one\n\n\nfour`, 'entry')).toEqual(['one\n\n', 'four']);
  expect(parted('', 'entry')).toEqual(['', null]);
  expect((['result', 'thinking', 'entry', 'message'] as const).map(foldHeight)).toEqual([108, 63, 54, 192]);
});
