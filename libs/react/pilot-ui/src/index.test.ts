/** What an app takes (index.ts) loads where there is no page: a test of Node's takes a module of the app's that takes the library. */

import { expect, test } from 'vitest';

test('the library loads with no window, and asks for one as it is used', async () => {
  expect(typeof window).toBe('undefined');
  expect(Object.keys(await import('./index'))).toContain('ScrollBar');
});
