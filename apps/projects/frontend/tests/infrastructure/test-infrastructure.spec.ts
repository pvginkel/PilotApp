import type { RouteTestEvent, ToastTestEvent } from '@/lib/test/test-events';
import { test, expect } from '../support/fixtures';
import { emitTestEvent } from '../support/helpers/test-events';

const ROUTE_EVENT_KIND = 'route';

test.describe('Playwright bridge instrumentation', () => {
  test.beforeEach(({ auth }) => auth.createSession({ roles: ['editor'] }));

  test('captures route events emitted by the app', { tag: '@harness' }, async ({ page, frontendUrl, testEvents }) => {
    await page.goto(frontendUrl);

    const routeEvent = await testEvents.waitForEvent(event => event.kind === ROUTE_EVENT_KIND);

    expect(routeEvent.kind).toBe(ROUTE_EVENT_KIND);
    const typedRouteEvent = routeEvent as RouteTestEvent;
    expect(typedRouteEvent.to).toContain('/');
  });

  test('synthetic emitTestEvent plumbing delivers payloads to the buffer', { tag: '@harness' }, async ({ page, frontendUrl, testEvents }) => {
    await page.goto(frontendUrl);

    const toastPayload: Omit<ToastTestEvent, 'timestamp'> = {
      kind: 'toast',
      level: 'info',
      message: 'bridge-synthetic-event',
    };

    await emitTestEvent(page, toastPayload);

    const toastEvent = await testEvents.waitForEvent(event => {
      return event.kind === 'toast' && event.message === 'bridge-synthetic-event';
    });

    const typedToastEvent = toastEvent as ToastTestEvent;
    expect(typedToastEvent.message).toBe('bridge-synthetic-event');
  });
});
