/**
 * The fetch the generated API client sends every request through (`scripts/generate-api.js`): the
 * browser's, each request that tells the connection's speed timed on its way (`late-request.ts`).
 */

import { tellsSpeed, timed } from '@/lib/late-request';

export function appFetch(request: Request): Promise<Response> {
  return tellsSpeed(request.url) ? timed(fetch(request)) : fetch(request);
}
