import type { Page } from '@playwright/test';

/**
 * The app's one question of an act that asks first (pilot-ui's ask.tsx), `testId` its popover's: a question in
 * words' head and lines, its act and Cancel, and the clear layer over the page under it. One stands
 * at a time, in the page's body.
 */
export function askOf(page: Page, testId: string) {
  const root = page.getByTestId(testId);
  return {
    root,
    head: root.getByTestId(`${testId}.head`),
    lines: root.getByTestId(`${testId}.line`),
    yes: root.getByTestId(`${testId}.yes`),
    cancel: root.getByTestId(`${testId}.cancel`),
    layer: page.getByTestId(`${testId}.layer`),
  };
}
