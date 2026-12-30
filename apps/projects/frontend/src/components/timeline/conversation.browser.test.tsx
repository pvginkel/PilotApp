/**
 * A conversation's open box on a phone (F150.24): the environment's chip in its head is its icon
 * alone (environment-chip.tsx), a button that shows the environment's full name in a popover.
 */

import { expect, test } from 'vitest';
import { page, userEvent, type Locator } from 'vitest/browser';
import { ConversationItem } from '@/components/timeline/conversation';
import { linker } from '@/lib/links';
import { boxOf } from 'pilot-ui/testing/boxes';
import { mount } from '@/testing/mount';
import { OnTimeline } from '@/testing/on-timeline';
import { ShellKeys } from '@/testing/shell-keys';
import { conversation } from '@/testing/timeline';
import { tap } from 'pilot-ui/testing/touch';
import { writes } from '@/testing/writes';

const NAME = 'RecipeBox-2';
const ENVIRONMENTS = linker({
  ticket_id_pattern: '[A-Z]+-\\d+',
  ticket_url_template: null,
  environment_link_base_url: 'https://kubecoder.example',
  environments: [{ id: 'env-2', name: NAME }],
});

/** A finger's tap on the middle of an element. */
async function tapOn(locator: Locator): Promise<void> {
  const box = boxOf(locator);
  await tap({ x: box.left + box.width / 2, y: box.top + box.height / 2 });
}

const middleOf = (locator: Locator) => boxOf(locator).top + boxOf(locator).height / 2;

test('on a phone the environment is its icon alone, linking nowhere, whose tap shows its name in a popover under it, closed by Esc, the icon and a tap outside it', async () => {
  await page.viewport(390, 844);
  const asked = conversation({ title: 'How is the fix going?', environment: { id: 'env-2', name: NAME }, session: 'ui-sweep-triage' });
  const screen = await mount(
    <OnTimeline>
      <ConversationItem conversation={asked} fresh={false} onFlashed={() => undefined} onStop={writes().stopConversation} />
      <ShellKeys />
    </OnTimeline>,
    { link: ENVIRONMENTS },
  );
  const head = screen.getByTestId('timeline.conversation.head');
  const kind = screen.getByTestId('timeline.conversation.kind');
  const chip = screen.getByTestId('timeline.conversation.environment');
  const icon = screen.getByTestId('timeline.conversation.environment.icon');
  const popover = screen.getByTestId('timeline.conversation.environment.popover');

  await expect.element(icon.css('svg')).toBeVisible();
  await expect.element(icon).toHaveAccessibleName(NAME);
  await expect.element(icon).toHaveAttribute('aria-expanded', 'false');
  expect(head.css('a, [role="link"]').query()).toBeNull();
  await expect.element(chip.css('.chip-label')).not.toBeVisible();
  expect(boxOf(chip).width).toBeLessThan(30);
  // Its icon sits on the head's text as the kind's does, lowered once and not twice.
  expect(Math.abs(middleOf(icon.css('svg')) - middleOf(kind.css('svg')))).toBeLessThan(1);

  expect(popover.query()).toBeNull();
  await tapOn(icon);
  await expect.element(popover).toHaveTextContent(NAME);
  await expect.element(popover).toHaveAccessibleName(NAME);
  await expect.element(icon).toHaveAttribute('aria-expanded', 'true');
  // Under the icon, and on the screen.
  expect(boxOf(popover).top).toBeGreaterThan(boxOf(icon).bottom);
  expect(boxOf(popover).left).toBeGreaterThanOrEqual(0);
  expect(boxOf(popover).right).toBeLessThanOrEqual(390);

  await userEvent.keyboard('{Escape}');
  await expect.element(popover).not.toBeInTheDocument();
  for (const away of [icon, kind]) {
    await tapOn(icon);
    await expect.element(popover).toBeVisible();
    await tapOn(away);
    await expect.element(popover).not.toBeInTheDocument();
  }
});
