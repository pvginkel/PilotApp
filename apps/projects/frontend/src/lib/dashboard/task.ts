/**
 * A task's answer as a read (F154.6): a route starts the task and answers its id at once, and the
 * server sends the task's events over the stream the page holds, to the person who started it
 * alone, its result in its `task_completed` event and its failure's words in `task_failed`. The
 * stream is heard from before the task is started, since its events may come before the start's
 * answer.
 *
 * A task the page no longer waits on is cancelled (F154.11), `POST
 * /api/projects/ui/tasks/<id>/cancel`, which stops a count at its running statement: a read
 * cancelled, once its start has answered the task's id, and every task the page still waits on as
 * the page goes away, since the stream it was asked on may stand on for another of the person's
 * tabs (the SharedWorker's one stream, `sse-worker.ts`), and the server cancels a count only as
 * that stream ends.
 */

import type { SseContextValue } from '@/contexts/sse-context-base';
import { toApiError } from '@/lib/api/api-error';
import { api } from '@/lib/api/client';

/** The stream's listener, `useSseContext().addEventListener`. */
export type Listen = SseContextValue['addEventListener'];

/** A task's event as the stream carries it (`backend/app/schemas/task_schema.py`, `TaskEvent`). */
interface TaskEvent {
  task_id: string;
  event_type: string;
  data: unknown;
}

/** The tasks the page waits on, by their ids. */
const waited = new Set<string>();

/** The task `id` cancelled; a request that outlives the page where it is `kept`. */
function sendCancel(id: string, kept: boolean): void {
  void api.POST('/api/projects/ui/tasks/{task_id}/cancel', { params: { path: { task_id: id } }, keepalive: kept }).then(({ error, response }) => {
    // A task that ended meanwhile is no longer found.
    if (error !== undefined && response.status !== 404) throw toApiError(error, response.status);
  });
}

function goingAway(): void {
  for (const id of waited) sendCancel(id, true);
  waited.clear();
}

/** The page waits on the task `id` until `waitEnds` or `cancelTask`, and cancels it as it goes away. */
export function waitOn(id: string): void {
  if (waited.size === 0) window.addEventListener('pagehide', goingAway);
  waited.add(id);
}

/** The page waits on the task `id` no longer, which has ended. */
export function waitEnds(id: string): void {
  waited.delete(id);
  if (waited.size === 0) window.removeEventListener('pagehide', goingAway);
}

/** The task `id` cancelled, which the page no longer waits on. */
export function cancelTask(id: string): void {
  waitEnds(id);
  sendCancel(id, false);
}

/** The answer of the task `start` starts, which answers its id; `signal` cancels the wait, and the task with it. */
export async function taskAnswer<T>(listen: Listen, signal: AbortSignal, start: () => Promise<string>): Promise<T> {
  const heard: TaskEvent[] = [];
  let take: ((event: TaskEvent) => void) | null = null;
  const stop = listen('task_event', (data) => {
    const event = data as TaskEvent;
    if (take === null) heard.push(event);
    else take(event);
  });
  try {
    const id = await start();
    waitOn(id);
    try {
      return await new Promise<T>((resolve, reject) => {
        const cancelled = () => reject(signal.reason);
        if (signal.aborted) {
          cancelled();
          return;
        }
        signal.addEventListener('abort', cancelled, { once: true });
        take = (event) => {
          if (event.task_id !== id) return;
          if (event.event_type === 'task_completed') resolve(event.data as T);
          else if (event.event_type === 'task_failed') reject(new Error((event.data as { error: string }).error));
        };
        heard.splice(0).forEach(take);
      });
    } finally {
      if (signal.aborted) cancelTask(id);
      else waitEnds(id);
    }
  } finally {
    stop();
  }
}
