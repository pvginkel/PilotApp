/** The colour the reader tells an event in, on the rail and on a call's bar (F165.3). */

import { describe, expect, test } from 'vitest';
import { toneOf } from '@/lib/dashboard/events';

describe('A call’s bar', () => {
  test('tells an error and a cache miss in the danger colour, a tool’s output saved muted, and anything else, the labeller’s kinds among them, in the warning’s', () => {
    expect([toneOf('api_error', true), toneOf('gate_red', true), toneOf('cache_miss', false)]).toEqual(['danger', 'danger', 'danger']);
    expect([toneOf('compaction', false), toneOf('gate_slow', false), toneOf('output_saved', false)]).toEqual(['warning', 'warning', 'quiet']);
  });
});
