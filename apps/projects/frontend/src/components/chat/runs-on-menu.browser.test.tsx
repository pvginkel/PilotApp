/**
 * The `…` menu of a new chat's composer (runs-on-menu.tsx; F178.6), at its box's foot: Model and
 * Effort as the server offers them, a check on each chosen one and "Default" by the server's; a pick
 * keeps it open, and Esc or a press outside closes it. That the offer is the server's, and that the
 * first Send makes the chat on what is picked, are tests/chats/new-chat.spec.ts's.
 */

import { useState } from 'react';
import { expect, test } from 'vitest';
import { userEvent } from 'vitest/browser';
import { RunsOnMenu } from '@/components/chat/runs-on-menu';
import { DEFAULTS, runsOnOf, type Offer } from '@/lib/chat/runs-on';
import { boxOf, textsOf } from 'pilot-ui/testing/boxes';
import { Box } from '@/testing/chat';
import { mount } from '@/testing/mount';
import { ShellKeys } from '@/testing/shell-keys';

const OFFER: Offer = {
  default_model: 'opus',
  default_reasoning_effort: 'xhigh',
  models: ['sonnet', 'opus', 'fable'],
  reasoning_efforts: ['low', 'medium', 'high', 'xhigh', 'max'],
};

/** A new chat's composer at the page's foot, on what is picked in its menu. */
function NewChat() {
  const [picked, setPicked] = useState(DEFAULTS);
  return (
    <div className="flex h-window flex-col justify-between">
      <ShellKeys />
      <h1>New chat</h1>
      <Box home="feed" runsOn={runsOnOf(OFFER, picked)} menu={<RunsOnMenu offer={OFFER} picked={picked} onPick={setPicked} disabled={false} />} />
    </div>
  );
}

test('at the foot’s left it offers the model and the effort, a check on the chosen one and “Default” by the server’s; a pick keeps it open, a press outside or Esc closes it', async () => {
  const screen = await mount(<NewChat />);
  const [box, field, foot, runsOn, button] = ['box', 'field', 'foot', 'runs-on', 'menu.button'].map((part) => screen.getByTestId(`chat.composer.${part}`));
  const menu = screen.getByRole('menu', { name: 'The chat’s menu' });
  const [models, efforts] = ['Model', 'Effort'].map((name) => menu.getByRole('group', { name }));
  const checked = () => textsOf(menu.getByRole('menuitemradio', { checked: true }));

  // At the foot's left, before the model and effort and Send.
  expect(foot.element().children).toHaveLength(3);
  expect(boxOf(button).x).toBeLessThan(boxOf(runsOn).x);
  await expect.element(button).toHaveAttribute('title', 'More');
  await expect.element(button).toHaveAccessibleName('The chat’s menu');
  await expect.element(runsOn).toHaveTextContent('Opus · Extra');

  // Opening upward over the chat, 6 px over the box, flush with its left edge.
  await field.click();
  await button.click();
  await expect.element(menu).toBeVisible();
  await expect.element(button).toHaveAttribute('aria-expanded', 'true');
  expect(boxOf(menu).x).toBeCloseTo(boxOf(box).x, 0);
  expect(boxOf(menu).bottom).toBeCloseTo(boxOf(box).y - 6, 0);

  // Model and Effort in the offer's order, a check on the server's default, "Default" beside it, and no Start new chat.
  expect(textsOf(models.css('.grow'))).toEqual(['Sonnet', 'Opus', 'Fable']);
  expect(textsOf(efforts.css('.grow'))).toEqual(['Low', 'Medium', 'High', 'Extra', 'Max']);
  expect(checked()).toEqual(['OpusDefault', 'ExtraDefault']);
  await expect.element(menu.css('.pick-default')).toHaveLength(2);
  await expect.element(menu.getByRole('menuitemradio')).toHaveLength(8);
  expect(menu.getByRole('menuitem').query()).toBeNull();

  // A pick keeps it open; the check moves, "Default" stays by the server's, the foot shows the pick.
  await models.getByRole('menuitemradio', { name: 'Sonnet' }).click();
  await expect.element(menu).toBeVisible();
  expect(checked()).toEqual(['Sonnet', 'ExtraDefault']);
  await expect.element(models.css('.pick-default')).toHaveLength(1);
  await expect.element(runsOn).toHaveTextContent('Sonnet · Extra');
  await efforts.getByRole('menuitemradio', { name: 'High' }).click();
  expect(checked()).toEqual(['Sonnet', 'High']);
  await expect.element(runsOn).toHaveTextContent('Sonnet · High');

  // Esc closes it, the focus back in the field; a press outside it closes it too.
  await userEvent.keyboard('{Escape}');
  await expect.element(menu).not.toBeInTheDocument();
  await expect.element(field).toHaveFocus();
  await button.click();
  await expect.element(menu).toBeVisible();
  await screen.getByRole('heading', { name: 'New chat' }).click();
  await expect.element(menu).not.toBeInTheDocument();
  await expect.element(runsOn).toHaveTextContent('Sonnet · High');
});
