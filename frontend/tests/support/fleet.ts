/**
 * A press on the Environments popup made as the fleet the browser holds moves on, before anything is
 * drawn again from the change: what a person presses on a row or a menu the fleet has just left
 * behind (F177.12). No page clock holds the popup for it: the clock holds TanStack Query's notice to
 * its observers, a timer, and nothing else, while any render of the popup reads the cache as it
 * stands, through React's scheduler, which no clock holds.
 */

import type { Locator } from '@playwright/test';

/**
 * Presses `target` in the page as the fleet the browser holds moves on, before it is drawn again
 * from the change: the change of `fleet_changed` that has the environment at `status`, or, at null,
 * has it leave. The press is a click, or with `key` that key's keydown on the target. The page's SSE
 * test event comes before the change is written, and the press it queues runs as soon as the
 * event's handler has returned, ahead of whatever draws the popup again: TanStack Query tells its
 * observers through a timer, and React renders in tasks of its scheduler's.
 */
export async function pressAsItMoves(target: Locator, change: { env: string; status: string | null }, { key }: { key?: string } = {}): Promise<void> {
  await target.evaluate((element, { env, status, key }) => {
    type Emit = (event: { kind: string; streamId?: string; phase?: string; data?: unknown }) => unknown;
    const bridge = window as unknown as { __playwright_emitTestEvent: Emit };
    const emit = bridge.__playwright_emitTestEvent;
    const press = () => {
      if (key === undefined) (element as HTMLElement).click();
      else element.dispatchEvent(new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true }));
    };
    bridge.__playwright_emitTestEvent = (event) => {
      if (event.kind === 'sse' && event.streamId === 'fleet_changed' && event.phase === 'message') {
        const { environments, left } = event.data as { environments: { env_id: string; status: string }[]; left: string[] };
        const moved = status === null ? left.includes(env) : environments.some((environment) => environment.env_id === env && environment.status === status);
        if (moved) {
          bridge.__playwright_emitTestEvent = emit;
          queueMicrotask(press);
        }
      }
      return emit(event);
    };
  }, { ...change, key });
}
