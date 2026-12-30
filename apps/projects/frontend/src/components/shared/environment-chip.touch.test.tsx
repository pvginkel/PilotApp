/**
 * The env chip on a phone, in a work item's session log's head (environment-chip.tsx): its icon alone,
 * a button named after the environment, whose tap shows the full name in a popover under it, on the
 * screen, and whose next tap closes it. Off a phone it is the environment's name
 * (session-log-head.browser.test.tsx, under overlay/); a conversation's transcript's on a phone is
 * conversation-overlay.touch.test.tsx's, there too.
 */

import { expect, test } from 'vitest';
import { page, type Locator } from 'vitest/browser';
import { boxOf } from 'pilot-ui/testing/boxes';
import { mount } from '@/testing/mount';
import { SessionLog } from '@/testing/session-log';
import { Opened } from '@/testing/sheet';
import { work } from '@/testing/timeline';
import { tap } from 'pilot-ui/testing/touch';

const NAME = 'recipebox-triage-example-0f3c1a';

async function tapOn(part: Locator): Promise<void> {
  const { x, y, width, height } = boxOf(part);
  await tap({ x: x + width / 2, y: y + height / 2 });
}

test('is its icon alone in a session log’s view, whose tap shows the full name in a popover under it, on the screen, and the next closes it', async () => {
  await page.viewport(390, 844);
  const screen = await mount(
    <Opened view>
      <SessionLog work={work({ environment: { id: 'env-1', name: NAME } })} />
    </Opened>,
  );
  const chip = screen.getByTestId('session-log.environment');
  const icon = screen.getByTestId('session-log.environment.icon');
  const popover = screen.getByTestId('session-log.environment.popover');
  await expect.element(chip.css('.chip-label')).not.toBeVisible();
  await expect.element(icon).toHaveAccessibleName(NAME);
  expect(popover.query()).toBeNull();

  await tapOn(icon);
  await expect.element(popover).toHaveTextContent(NAME);
  const [under, pop] = [boxOf(icon), boxOf(popover)];
  expect(pop.top).toBeGreaterThan(under.bottom);
  expect(pop.left).toBeGreaterThanOrEqual(0);
  expect(pop.right).toBeLessThanOrEqual(390);
  await tapOn(icon);
  await expect.element(popover).not.toBeInTheDocument();
});
