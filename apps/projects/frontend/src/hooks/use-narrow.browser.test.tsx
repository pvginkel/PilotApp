/**
 * What tells the narrow width from a phone (use-narrow.ts, pilot-ui's use-phone.ts; F98.2, F98.3): a
 * window from 744 px on a desktop's screen is narrow, however short, and one under it a phone's; a phone on
 * its side, whose screen is under 600 px one way, is one still and never at the narrow width.
 */

import { describe, expect, onTestFinished, test } from 'vitest';
import { cdp, page } from 'vitest/browser';
import { usePhone } from 'pilot-ui';
import { useNarrow } from '@/hooks/use-narrow';
import { mount } from '@/testing/mount';

function Frame() {
  const [phone, narrow] = [usePhone(), useNarrow()];
  return <p data-testid="frame">{[phone && 'phone', narrow && 'narrow'].filter(Boolean).join(' and ') || 'wide'}</p>;
}

/** The window at a size on a desktop's screen, to the test's end: page.viewport() gives it a screen of its own size, a phone's where it is short. */
async function onDesktop(width: number, height: number) {
  const over = async (screenWidth: number, screenHeight: number) => {
    await cdp().send('Emulation.setDeviceMetricsOverride', { width, height, screenWidth, screenHeight, deviceScaleFactor: 1, mobile: false });
  };
  await page.viewport(width, height);
  await over(1920, 1080);
  onTestFinished(() => over(width, height));
}

describe('A window', () => {
  for (const { width, height, frame } of [
    { width: 743, height: 800, frame: 'phone' },
    { width: 744, height: 800, frame: 'narrow' },
    { width: 1280, height: 420, frame: 'wide' },
  ]) {
    test(`of ${width} by ${height} on a desktop’s screen is ${frame}`, async () => {
      const screen = await mount(<Frame />);
      await onDesktop(width, height);
      await expect.element(screen.getByTestId('frame')).toHaveTextContent(frame);
    });
  }
});

test('a phone on its side is a phone, as it is upright, and never at the narrow width', async () => {
  const screen = await mount(<Frame />);
  const frame = screen.getByTestId('frame');
  await expect.element(frame).toHaveTextContent('wide');
  // The screen turns with the window.
  for (const [width, height] of [
    [915, 412],
    [412, 915],
    [915, 412],
  ]) {
    await page.viewport(width, height);
    await expect.poll(() => window.innerWidth).toBe(width);
    await expect.element(frame).toHaveTextContent('phone');
  }
});
