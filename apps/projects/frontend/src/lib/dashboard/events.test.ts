/**
 * The kinds of event a chart draws (F164.2): the errors alone until chosen, a choice kept only where it
 * departs from that; and a kind's sign, one of its own for each of Pilot's, the dot for any other.
 */

import { describe, expect, test } from 'vitest';
import { eventDrawn, eventTurned, signOf } from '@/lib/dashboard/events';

describe('A kind of event', () => {
  test('is drawn as the chart has it until it is chosen, and a choice is kept where it departs from that alone', () => {
    expect([eventDrawn(null, 'burnt', true), eventDrawn(null, 'stirred', false)]).toEqual([true, false]);
    const off = eventTurned(null, 'burnt', true);
    expect(off).toEqual([{ kind: 'burnt', drawn: false }]);
    expect(eventDrawn(off, 'burnt', true)).toBe(false);
    const both = eventTurned(off, 'stirred', false);
    expect(both).toEqual([{ kind: 'burnt', drawn: false }, { kind: 'stirred', drawn: true }]);
    expect(eventTurned(both, 'burnt', true)).toEqual([{ kind: 'stirred', drawn: true }]);
    expect(eventTurned(off, 'burnt', true)).toBeNull();
    // A link may write out what the chart draws by itself.
    expect(eventTurned([{ kind: 'burnt', drawn: true }], 'burnt', true)).toEqual([{ kind: 'burnt', drawn: false }]);
  });

  test('has a sign of its own where it is one of Pilot’s, and the dot where it is any other', () => {
    const own = ['api_retry', 'api_error', 'hook_error', 'model_fallback', 'max_tokens', 'refusal', 'output_saved', 'interrupt', 'denied', 'compaction', 'rewind', 'cache_miss', 'past_ttl'];
    const dot = signOf('burnt');
    expect(dot).toMatchObject({ shape: 'disc', dot: true });
    expect(new Set([dot, ...own.map(signOf)].map((sign) => JSON.stringify(sign))).size).toBe(own.length + 1);
    // No name a kind may have is one of the language's own.
    expect([signOf('constructor'), signOf('toString')]).toEqual([dot, dot]);
  });
});
