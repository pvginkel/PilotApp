/** Which requests tell that the connection has gone slow (late-request.ts; F149). */

import { expect, test } from 'vitest';
import { tellsSpeed } from '@/lib/late-request';

test('a request tells the connection’s speed, but the analysis dashboard’s, whose reads run up to its engine’s timeout', () => {
  const told = ['/api/projects', '/api/people/self/app-pages', '/api/dashboard/values', '/api/dashboard/rows?view=t%3Dall'].map((path) => [
    path,
    tellsSpeed(`https://pilot.example${path}`),
  ]);
  expect(told).toEqual([
    ['/api/projects', true],
    ['/api/people/self/app-pages', true],
    ['/api/dashboard/values', false],
    ['/api/dashboard/rows?view=t%3Dall', false],
  ]);
});
