/** What the tests of what may be pre-approved share (usage-ahead.tsx): its place, and how its buttons stand and are drawn. */

import type { ReactNode } from 'react';
import { boxOf } from 'pilot-ui/testing/boxes';
import { expect } from 'vitest';
import type { Locator } from 'vitest/browser';

/** The section in the ring's popover, in the flow of the page. */
export function InPopover({ children }: { children: ReactNode }) {
  return (
    <div className="popover usage-pop" style={{ position: 'static' }} data-testid="popover">
      <div className="popover-body">{children}</div>
    </div>
  );
}

/** Where each part stands, to the hundredth of a pixel. */
export const places = (...parts: Locator[]) =>
  parts.map(boxOf).map(({ x, y, width, height }) => [x, y, width, height].map((length) => Math.round(length * 100) / 100));

/** Whether a button is drawn as given: pressed, in the muted primary, its check before its label. */
export async function expectGiven(button: Locator, given: boolean): Promise<void> {
  await expect.element(button).toHaveAttribute('aria-pressed', String(given));
  await expect.element(button).toHaveClass(given ? 'btn btn-sm btn-soft' : 'btn btn-sm', { exact: true });
  expect(button.css('.lucide-check').elements()).toHaveLength(given ? 1 : 0);
}
