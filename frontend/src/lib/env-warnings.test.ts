/**
 * Pilot's warnings on an act of the Environments popup, before KubeCoder's text (F177.9, F177.13);
 * the questions they stand in, and that a turn starting counts as one running, are
 * tests/chats/popup-warnings.spec.ts's and the backend's.
 */

import { expect, test } from 'vitest';
import { warningLines } from '@/lib/env-warnings';

const NONE = { running: [], waiting: [], store: false };

test('a work item’s turn there: Kill asks with its line, Stop’s adding that it breaks the run', () => {
  const line = 'example-1 is running the work item “Moving the shed sensors”.';
  const running = { ...NONE, running: ['Moving the shed sensors'] };
  expect(warningLines('kill', 'example-1', running)).toEqual([line]);
  expect(warningLines('stop', 'example-1', running)).toEqual([line, 'Stopping it breaks that run.']);
});

test('the store: Stop, Kill, Restart, Reset and Delete ask with the store’s line, and with none on any other', () => {
  for (const verb of ['stop', 'kill', 'restart', 'reset', 'delete'] as const) {
    expect(warningLines(verb, 'store-1', { ...NONE, store: true }), verb).toEqual([
      "This is the environment Pilot's brain runs in. While it is down, Pilot answers no chat and runs no work.",
    ]);
    expect(warningLines(verb, 'example-1', NONE), verb).toEqual([]);
  }
});
