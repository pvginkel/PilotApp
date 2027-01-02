/**
 * A task's answer as a read (F154.6): a route starts the task and answers its id at once, and the
 * server sends the task's events on the channel of the id that the page asked with, its result in its
 * `task_completed` event and its failure's words in `task_failed`. The page hears that channel from
 * before it asks, since the events may come before the start's answer. An answer that came while the
 * stream was broken is lost, so a task under way as the stream is back is cancelled and asked for again.
 *
 * A task the page no longer waits on is cancelled (F154.11), `POST
 * /api/projects/ui/tasks/<id>/cancel`, which stops a count at its running statement: a read
 * cancelled, once its start has answered the task's id, and every task the page still waits on as
 * the page goes away, which nobody else tells the server of.
 */

import { toApiError } from '@/lib/api/api-error';
import { api } from '@/lib/api/client';
import { tasksOf } from '@/lib/channel-names';
import { follow } from '@/lib/channels';
import { makeUniqueToken } from '@/lib/utils/random';

/** What the page asks for its tasks with. Whoever knows it can hear what they answer. */
const PAGE = makeUniqueToken(32);

/** The channel of the page's tasks. */
export const TASKS = tasksOf(PAGE);

/** A task's event (`backend/app/schemas/task_schema.py`, `TaskEvent`). */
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
function waitOn(id: string): void {
  if (waited.size === 0) window.addEventListener('pagehide', goingAway);
  waited.add(id);
}

/** The page waits on the task `id` no longer, which has ended. */
function waitEnds(id: string): void {
  waited.delete(id);
  if (waited.size === 0) window.removeEventListener('pagehide', goingAway);
}

/** The task `id` cancelled, which the page no longer waits on. */
function cancelTask(id: string): void {
  waitEnds(id);
  sendCancel(id, false);
}

interface Asked {
  /** Cancels the wait, and the task with it. */
  signal: AbortSignal;
  /** Asks for the task with the page's id, and answers the task's own. */
  start: (requestId: string) => Promise<string>;
  /** What the task has answered so far, as an update of its progress carries it. */
  onProgress?: (data: unknown) => void;
}

/** What is told of the task waited on: what it has answered so far, and how it ended. */
interface Told {
  progress?: (data: unknown) => void;
  completed: (answer: unknown) => void;
  failed: (error: Error) => void;
}

/** The task that `start` starts, asked for anew at each `ask`. The one asked for last is waited on alone, until it is `over`. */
class AskedTask {
  /** Nothing is waited for any more: a start that answers from here on has its task cancelled. */
  over = false;
  private readonly start: Asked['start'];
  private readonly told: Told;
  /** The task waited on, once its start has answered; what was heard until then may be of it. */
  private task: string | null = null;
  private heard: TaskEvent[] = [];
  /** Which asking is the last. */
  private asking = 0;

  constructor(start: Asked['start'], told: Told) {
    this.start = start;
    this.told = told;
  }

  /** Asks for the task, the one asked for before cancelled. */
  async ask(): Promise<void> {
    const own = ++this.asking;
    this.cancel();
    const id = await this.start(PAGE);
    if (this.over || own !== this.asking) {
      cancelTask(id);
      return;
    }
    this.task = id;
    waitOn(id);
    const came = this.heard;
    this.heard = [];
    came.forEach((event) => this.take(event));
  }

  /** Hears an event of one of the page's tasks. */
  hear(event: TaskEvent): void {
    if (this.task === null) this.heard.push(event);
    else this.take(event);
  }

  cancel(): void {
    if (this.task !== null) cancelTask(this.task);
    this.task = null;
  }

  private take({ task_id, event_type, data }: TaskEvent): void {
    if (this.over || task_id !== this.task) return;
    if (event_type === 'progress_update') this.told.progress?.((data as { data: unknown }).data);
    else if (event_type === 'task_completed') {
      waitEnds(task_id);
      this.told.completed(data);
    } else if (event_type === 'task_failed') {
      waitEnds(task_id);
      this.told.failed(new Error((data as { error: string }).error));
    }
  }
}

/** The answer of the task `start` starts. */
export function taskAnswer<T>({ signal, start, onProgress }: Asked): Promise<T> {
  return new Promise<T>((resolve, reject) => {
    const settle = (by: () => void) => {
      if (task.over) return;
      task.over = true;
      unfollow();
      signal.removeEventListener('abort', cancelled);
      by();
    };
    const failed = (error: Error) => settle(() => reject(error));
    const cancelled = () =>
      settle(() => {
        task.cancel();
        reject(signal.reason);
      });
    const task = new AskedTask(start, { progress: onProgress, completed: (answer) => settle(() => resolve(answer as T)), failed });
    const unfollow = follow([TASKS], {
      hears: { task_event: (data) => task.hear(data as TaskEvent) },
      live: () => void task.ask().catch(failed),
    });
    signal.addEventListener('abort', cancelled, { once: true });
    if (signal.aborted) cancelled();
  });
}
