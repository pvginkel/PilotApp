/**
 * An exception shown in a toast, as Playwright hears of it from the app in test mode. It takes a page
 * for its `window`, where Playwright exposes the binding the app calls: a function of the test's own
 * stands there.
 */

import { expect, onTestFinished, test, vi } from 'vitest';
import type { TestEvent } from '@/lib/test/test-events';
import { createInstrumentedToastWrapper } from '@/lib/test/toast-instrumentation';
import { newToasts } from '@/testing/mount';

test('showException instrumentation exposes exception details to Playwright', () => {
  const heard: TestEvent[] = [];
  vi.stubEnv('VITE_TEST_MODE', 'true');
  window.__playwright_emitTestEvent = (event) => void heard.push(event);
  onTestFinished(() => {
    vi.unstubAllEnvs();
    delete window.__playwright_emitTestEvent;
  });

  createInstrumentedToastWrapper(newToasts()).showException('toast exception integration', new Error('toast exception wiring'));

  expect(heard).toEqual([
    expect.objectContaining({
      kind: 'toast',
      message: 'toast exception integration',
      exception: expect.objectContaining({
        message: expect.stringContaining('toast exception wiring'),
        stack: expect.stringContaining('toast exception wiring'),
      }),
    }),
  ]);
});
