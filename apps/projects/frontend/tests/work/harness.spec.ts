/**
 * The fake controller of the worker's backend across the specs of one worker (design 2 §12): a spec
 * that dropped every stream it serves goes on with the controller answering, and so does the next. That
 * a work item's start gets an environment of it, created or taken, and is held while it is unreachable,
 * is backend/tests/services/session_start/'s, and the fake itself backend/tests/services/fake_controller/'s.
 */

import { test, expect } from '../support/fixtures';

test.describe('The fake controller, its streams dropped', () => {
  test.describe.configure({ mode: 'serial' });

  test('a spec that drops every stream goes on with the controller answering', { tag: '@harness' }, async ({ controller, conditions }) => {
    await controller.dropStreams();
    expect(await conditions.read()).toEqual([]);
  });

  test('the next spec starts with the controller answering', { tag: '@harness' }, async ({ conditions }) => {
    expect(await conditions.read()).toEqual([]);
  });
});
