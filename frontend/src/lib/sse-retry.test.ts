/** The wait before a live stream that failed is opened again (sse-retry.ts; F149). */

import { expect, test } from 'vitest';
import { retryDelay } from '@/lib/sse-retry';

test('the stream is opened again after 1, 2 and 4 s, then every 5 s, for as long as it takes', () => {
  expect([1, 2, 3, 4, 5, 6, 60].map(retryDelay)).toEqual([1_000, 2_000, 4_000, 5_000, 5_000, 5_000, 5_000]);
});
