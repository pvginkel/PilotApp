/**
 * The fetch the generated API client (`scripts/generate-api.js`) sends every request through: the
 * frame's own (pilot-core-frame). One that came too late for the sign-in waits until the shell has
 * renewed that, and is sent once more. Each that tells the connection's speed (`call-speed.ts`) is
 * timed on its way, the wait for a renewal with it, and the shell shows one that takes too long.
 */

import { tellsSpeed } from '@/lib/call-speed';
import { frame } from '@/lib/frame';

export function appFetch(request: Request): Promise<Response> {
  const { send, timed } = frame();
  const answer = send(request);
  return tellsSpeed(request.url) ? timed(answer) : answer;
}
