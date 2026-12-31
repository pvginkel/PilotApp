/** What an app takes (index.ts) loads where there is no page: a test of Node's takes a module of the app's that takes the library. */

import { expect, test } from 'vitest';

test('the library loads with no window', async () => {
  expect(typeof window).toBe('undefined');
  expect(Object.keys(await import('./index')).sort()).toEqual(['VERSION', 'callTimes', 'channelsBy', 'connectToShell', 'isUnder', 'keptAsWritten', 'pageAt', 'signedInCalls', 'told']);
});
