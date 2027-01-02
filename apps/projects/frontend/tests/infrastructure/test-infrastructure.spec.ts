import type { RouteTestEvent, UiStateTestEvent } from '@/lib/test/test-events';
import { test, expect } from '../support/fixtures';
import { emitTestEvent } from '../support/helpers/test-events';

const ROUTE_EVENT_KIND = 'route';

test.describe('Playwright bridge instrumentation', () => {
  test.beforeEach(async ({ people }) => void (await people.signIn()));

  test('captures route events emitted by the app', { tag: '@harness' }, async ({ page, frontendUrl, testEvents }) => {
    await page.goto(frontendUrl);

    const routeEvent = await testEvents.waitForEvent(event => event.kind === ROUTE_EVENT_KIND);

    expect(routeEvent.kind).toBe(ROUTE_EVENT_KIND);
    const typedRouteEvent = routeEvent as RouteTestEvent;
    expect(typedRouteEvent.to).toContain('/');
  });

  test('synthetic emitTestEvent plumbing delivers payloads to the buffer', { tag: '@harness' }, async ({ page, frontendUrl, testEvents }) => {
    await page.goto(frontendUrl);

    const payload: Omit<UiStateTestEvent, 'timestamp'> = {
      kind: 'ui_state',
      scope: 'bridge-synthetic-event',
      phase: 'ready',
    };

    await emitTestEvent(page, payload);

    const event = await testEvents.waitForEvent(event => {
      return event.kind === 'ui_state' && event.scope === 'bridge-synthetic-event';
    });

    expect((event as UiStateTestEvent).phase).toBe('ready');
  });
});
