/** A label cut to its room with the ellipsis, as a measure measures it (F164.1). */

import { expect, test } from 'vitest';
import { clip, type Measure } from '@/lib/dashboard/clip';

test('a label is cut to its room with the ellipsis after its longest start that fits, and kept whole where it fits', () => {
  // Every character 6 pixels wide, a bold one 7.
  const measure: Measure = (text, _size, weight) => text.length * (weight > 400 ? 7 : 6);
  expect(clip('Main thread', 66, measure)).toBe('Main thread');
  expect(clip('Main thread', 65, measure)).toBe('Main thre…');
  expect(clip('Explore · Find where the jars are counted', 90, measure)).toBe('Explore · Find…');
  // The spaces before the cut go with it.
  expect(clip('Turn 1 · brief', 48, measure)).toBe('Turn 1…');
  expect(clip('Main thread', 65, measure, 12, 600)).toBe('Main thr…');
});
